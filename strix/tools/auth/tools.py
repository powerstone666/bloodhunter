"""Run-scoped authenticated session store and JWT/token inspection tools."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agents import RunContextWrapper, function_tool

from strix.core.agents import AgentCoordinator


logger = logging.getLogger(__name__)

_store_lock = threading.RLock()
_SESSIONS: dict[str, dict[str, Any]] = {}
_store_path: Path | None = None

_ROLE_CLAIM_KEYS = (
    "role",
    "roles",
    "scope",
    "scopes",
    "permissions",
    "groups",
    "org_id",
    "tenant_id",
    "is_admin",
    "admin",
)


def _caller_agent_name(ctx: RunContextWrapper) -> str | None:
    inner = ctx.context if isinstance(ctx.context, dict) else {}
    agent_id = inner.get("agent_id")
    coordinator = inner.get("coordinator")
    if not isinstance(agent_id, str) or not isinstance(coordinator, AgentCoordinator):
        return None
    return coordinator.names.get(agent_id)


def _b64url_decode(segment: str) -> bytes:
    padded = segment + "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _decode_jwt(raw_token: str) -> dict[str, Any] | None:
    token = raw_token.strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    parts = token.split(".")
    if len(parts) != 3 or not parts[0] or not parts[1]:
        return None
    try:
        header = json.loads(_b64url_decode(parts[0]).decode("utf-8"))
        payload = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(header, dict) or not isinstance(payload, dict):
        return None

    now = time.time()
    exp = payload.get("exp")
    iat = payload.get("iat")
    expires_at: str | None = None
    is_expired: bool | None = None
    ttl_seconds: int | None = None
    if isinstance(exp, int | float):
        expires_at = datetime.fromtimestamp(exp, tz=UTC).isoformat()
        is_expired = exp <= now
        ttl_seconds = int(exp - now)

    issued_at: str | None = None
    if isinstance(iat, int | float):
        issued_at = datetime.fromtimestamp(iat, tz=UTC).isoformat()

    alg = str(header.get("alg", ""))
    observations: list[str] = []
    if alg.lower() == "none" or not alg:
        observations.append("Unsecured JWT algorithm ('none' or missing 'alg').")
    elif alg.upper().startswith("HS"):
        observations.append(f"Symmetric HMAC algorithm ({alg}) — test weak-secret signing.")
    if is_expired is True:
        observations.append("Token is expired — check if server still accepts expired tokens.")
    elif exp is None:
        observations.append("No 'exp' claim — token may never expire.")
    if "kid" in header:
        observations.append(
            f"Header includes 'kid' ({header['kid']}) — test kid injection/traversal."
        )
    if "jku" in header or "x5u" in header:
        observations.append("Header includes 'jku'/'x5u' — test remote key injection / SSRF.")

    role_claims = {key: payload[key] for key in _ROLE_CLAIM_KEYS if key in payload}
    return {
        "format": "jwt",
        "header": header,
        "payload": payload,
        "has_signature": bool(parts[2].strip()),
        "issued_at": issued_at,
        "expires_at": expires_at,
        "is_expired": is_expired,
        "ttl_seconds": ttl_seconds,
        "subject": payload.get("sub"),
        "issuer": payload.get("iss"),
        "audience": payload.get("aud"),
        "role_or_scope_claims": role_claims,
        "observations": observations,
    }


def _is_expired_iso(expires_at: str | None) -> bool | None:
    if not expires_at:
        return None
    try:
        dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.timestamp() <= time.time()


def hydrate_auth_sessions_from_disk(state_dir: Path) -> None:
    """Point the auth session store at ``{state_dir}/auth_sessions.json`` and load it."""
    global _store_path  # noqa: PLW0603
    _store_path = state_dir / "auth_sessions.json"
    with _store_lock:
        _SESSIONS.clear()
        if not _store_path.is_file():
            return
        try:
            data = json.loads(_store_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.exception("auth_sessions.json at %s is unreadable", _store_path)
            return
        if not isinstance(data, dict):
            return
        _SESSIONS.update(
            {
                actor: session
                for actor, session in data.items()
                if isinstance(actor, str) and isinstance(session, dict)
            }
        )
        logger.info("auth sessions hydrated from %s (%d)", _store_path, len(_SESSIONS))


def _persist_locked() -> None:
    path = _store_path
    if path is None:
        return
    try:
        payload = json.dumps(_SESSIONS, ensure_ascii=False, default=str)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp.write(payload)
            tmp_path = Path(tmp.name)
        tmp_path.replace(path)
    except OSError:
        logger.exception("auth session mirror to %s failed", path)


def _normalize_str_dict(raw: dict[str, Any] | None) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items() if str(k).strip() and v is not None}


def _save_session_impl(
    *,
    actor: str,
    target: str = "",
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
    bearer_token: str = "",
    role: str = "",
    username: str = "",
    notes: str = "",
    expires_at: str = "",
    agent_name: str | None = None,
) -> dict[str, Any]:
    actor_key = (actor or "").strip()
    if not actor_key:
        return {"success": False, "error": "actor cannot be empty (e.g. 'user_a', 'admin')."}

    clean_headers = _normalize_str_dict(headers)
    clean_cookies = _normalize_str_dict(cookies)
    clean_bearer = (bearer_token or "").strip()
    if clean_bearer.lower().startswith("bearer "):
        clean_bearer = clean_bearer[7:].strip()

    if clean_bearer and not any(k.lower() == "authorization" for k in clean_headers):
        clean_headers["Authorization"] = f"Bearer {clean_bearer}"

    if not clean_headers and not clean_cookies and not clean_bearer:
        return {
            "success": False,
            "error": "Provide at least one of headers, cookies, or bearer_token.",
        }

    resolved_expires = (expires_at or "").strip() or None
    jwt_info = _decode_jwt(clean_bearer) if clean_bearer else None
    if resolved_expires is None and jwt_info is not None:
        resolved_expires = jwt_info.get("expires_at")

    record: dict[str, Any] = {
        "actor": actor_key,
        "target": target.strip(),
        "role": role.strip(),
        "username": username.strip(),
        "headers": clean_headers,
        "cookies": clean_cookies,
        "bearer_token": clean_bearer,
        "expires_at": resolved_expires,
        "notes": notes.strip(),
        "saved_at": datetime.now(UTC).isoformat(),
        "saved_by": agent_name,
    }
    with _store_lock:
        _SESSIONS[actor_key] = record
        _persist_locked()

    return {
        "success": True,
        "actor": actor_key,
        "role": record["role"],
        "target": record["target"],
        "header_names": list(clean_headers),
        "cookie_names": list(clean_cookies),
        "has_bearer_token": bool(clean_bearer),
        "expires_at": resolved_expires,
        "message": (
            f"Saved auth session '{actor_key}'. Other agents can retrieve it with "
            f"get_auth_session(actor='{actor_key}') instead of logging in again."
        ),
    }


def saved_sessions() -> list[dict[str, Any]]:
    with _store_lock:
        return [dict(record) for record in _SESSIONS.values()]


def _get_session_impl(actor: str) -> dict[str, Any]:
    actor_key = (actor or "").strip()
    if not actor_key:
        return {"success": False, "error": "actor cannot be empty."}
    with _store_lock:
        record = _SESSIONS.get(actor_key)
        if record is None:
            return {
                "success": True,
                "found": False,
                "actor": actor_key,
                "available_actors": sorted(_SESSIONS),
                "message": f"No saved auth session for '{actor_key}'.",
            }
        data = dict(record)

    identity_actor: dict[str, Any] = {"actor": actor_key}
    if data.get("headers"):
        identity_actor["headers"] = dict(data["headers"])
    if data.get("cookies"):
        identity_actor["cookies"] = dict(data["cookies"])

    return {
        "success": True,
        "found": True,
        **data,
        "is_expired": _is_expired_iso(data.get("expires_at")),
        "identity_diff_actor": identity_actor,
    }


def _list_sessions_impl() -> dict[str, Any]:
    with _store_lock:
        items = [
            {
                "actor": actor,
                "role": rec.get("role", ""),
                "target": rec.get("target", ""),
                "username": rec.get("username", ""),
                "header_names": list((rec.get("headers") or {}).keys()),
                "cookie_names": list((rec.get("cookies") or {}).keys()),
                "has_bearer_token": bool(rec.get("bearer_token")),
                "expires_at": rec.get("expires_at"),
                "is_expired": _is_expired_iso(rec.get("expires_at")),
                "saved_at": rec.get("saved_at"),
            }
            for actor, rec in sorted(_SESSIONS.items())
        ]
    return {"success": True, "count": len(items), "sessions": items}


def _clear_session_impl(actor: str) -> dict[str, Any]:
    actor_key = (actor or "").strip()
    if not actor_key:
        return {"success": False, "error": "actor cannot be empty."}
    with _store_lock:
        removed = _SESSIONS.pop(actor_key, None)
        if removed is not None:
            _persist_locked()
    return {
        "success": True,
        "actor": actor_key,
        "removed": removed is not None,
    }


def _inspect_token_impl(token: str) -> dict[str, Any]:
    raw = (token or "").strip()
    if not raw:
        return {"success": False, "error": "token cannot be empty."}
    jwt_info = _decode_jwt(raw)
    if jwt_info is not None:
        return {"success": True, **jwt_info}
    return {
        "success": True,
        "format": "opaque",
        "length": len(raw),
        "looks_like_bearer": raw.lower().startswith("bearer "),
        "observations": ["Token is not a 3-part JWT; treat as an opaque session/API token."],
    }


@function_tool(timeout=15, strict_mode=False)
async def save_auth_session(
    ctx: RunContextWrapper,
    actor: str,
    target: str = "",
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
    bearer_token: str = "",
    role: str = "",
    username: str = "",
    notes: str = "",
    expires_at: str = "",
) -> str:
    """Save an authenticated session or token for reuse across all agents on this scan.

    Call this immediately after logging in (via browser, curl, or repeat_request)
    so other agents and `identity_diff` can reuse the live session without
    repeating the login flow.

    Args:
        actor: Short unique label for this identity (e.g. ``user_a``, ``user_b``, ``admin``).
        target: Target URL or origin this session authenticates against.
        headers: HTTP auth headers (e.g. ``{"Authorization": "Bearer ..."}``).
        cookies: Session cookies as key-value strings (e.g. ``{"session_id": "..."}``).
        bearer_token: Raw Bearer/JWT token (adds ``Authorization: Bearer ...`` header).
        role: Role or privilege level (e.g. ``standard_user``, ``admin``, ``tenant_a``).
        username: Account email or username used to log in.
        notes: Optional notes on how the session was obtained or how to refresh it.
        expires_at: Optional ISO-8601 expiration timestamp (auto-detected for JWTs).
    """
    return json.dumps(
        await asyncio.to_thread(
            _save_session_impl,
            actor=actor,
            target=target,
            headers=headers,
            cookies=cookies,
            bearer_token=bearer_token,
            role=role,
            username=username,
            notes=notes,
            expires_at=expires_at,
            agent_name=_caller_agent_name(ctx),
        ),
        ensure_ascii=False,
        default=str,
    )


@function_tool(timeout=15)
async def get_auth_session(ctx: RunContextWrapper, actor: str) -> str:
    """Retrieve a saved authenticated session by actor name.

    Returns the stored headers, cookies, bearer_token, expiration status, and a
    ready-to-use ``identity_diff_actor`` object for ``identity_diff``.

    Args:
        actor: Actor label previously passed to ``save_auth_session`` (e.g. ``user_a``).
    """
    _ = ctx
    return json.dumps(
        await asyncio.to_thread(_get_session_impl, actor),
        ensure_ascii=False,
        default=str,
    )


@function_tool(timeout=15)
async def list_auth_sessions(ctx: RunContextWrapper) -> str:
    """List all authenticated sessions currently saved for this scan without exposing raw secrets.

    Call this before attempting a login so you can reuse an existing valid session
    for the role you need.
    """
    _ = ctx
    return json.dumps(
        await asyncio.to_thread(_list_sessions_impl),
        ensure_ascii=False,
        default=str,
    )


@function_tool(timeout=15)
async def clear_auth_session(ctx: RunContextWrapper, actor: str) -> str:
    """Remove a stale or invalidated auth session from the shared store.

    Args:
        actor: Actor label to remove from the saved session store.
    """
    _ = ctx
    return json.dumps(
        await asyncio.to_thread(_clear_session_impl, actor),
        ensure_ascii=False,
        default=str,
    )


@function_tool(timeout=15)
async def inspect_auth_token(ctx: RunContextWrapper, token: str) -> str:
    """Decode and inspect a JWT or opaque auth token for claims, expiry, and security signals.

    Args:
        token: Raw token string or ``Bearer <token>`` header value to inspect.
    """
    _ = ctx
    return json.dumps(
        await asyncio.to_thread(_inspect_token_impl, token),
        ensure_ascii=False,
        default=str,
    )
