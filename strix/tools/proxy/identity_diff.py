"""Multi-actor differential replay (Identity-Diff) for BOLA/IDOR/BFLA detection."""

from __future__ import annotations

import asyncio
import functools
import hashlib
import json
import re
from typing import Any

from agents import RunContextWrapper, function_tool
from agents.tool import default_tool_timeout_error_message

from strix.core.action_approvals import check_action
from strix.tools.proxy import caido_api
from strix.tools.proxy.rewrite_rules import get_rewrite_registry
from strix.tools.proxy.tools import (
    _CHECKED_BODY_CHARS,
    _CREDENTIAL_HEADER_RE,
    _call,
    _ctx_client,
    _err,
    _flag_saved_logins,
    _no_client,
    _secrets,
)


_AUTH_HEADER_RE = re.compile(
    r"^(authorization|cookie|x-api-key|x-auth-token|x-access-token|x-csrf-token|x-xsrf-token)$",
    re.IGNORECASE,
)


def _body_sha256(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8", errors="replace")).hexdigest()[:16]


def _try_parse_json(body: str) -> Any | None:
    stripped = body.strip()
    if not stripped or stripped[0] not in "{[":
        return None
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        return None


def _diff_against_baseline(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    diff: dict[str, Any] = {
        "same_status": baseline["status_code"] == candidate["status_code"],
        "same_body_hash": baseline["body_sha256"] == candidate["body_sha256"],
        "length_delta": candidate["body_length"] - baseline["body_length"],
    }
    base_json = _try_parse_json(baseline["body_preview"])
    cand_json = _try_parse_json(candidate["body_preview"])
    if isinstance(base_json, dict) and isinstance(cand_json, dict):
        base_keys = set(base_json.keys())
        cand_keys = set(cand_json.keys())
        diff["json_keys_added"] = sorted(cand_keys - base_keys)
        diff["json_keys_removed"] = sorted(base_keys - cand_keys)
        diff["json_values_changed"] = sorted(
            k for k in (base_keys & cand_keys) if base_json[k] != cand_json[k]
        )

    base_ok = 200 <= (baseline["status_code"] or 0) < 300
    cand_ok = 200 <= (candidate["status_code"] or 0) < 300
    if base_ok and cand_ok and candidate["actor"] != baseline["actor"]:
        diff["authz_signal"] = (
            "identical_2xx_response" if diff["same_body_hash"] else "2xx_response_returned"
        )
    elif base_ok and candidate["status_code"] in {401, 403}:
        diff["authz_signal"] = "enforced_denied"
    else:
        diff["authz_signal"] = "diverged"
    return diff


def _prepare_actor_request(
    *,
    original: Any,
    base_components: dict[str, Any],
    actor: dict[str, Any],
    rewrite_registry: Any,
) -> tuple[Any, bytes, dict[str, Any]]:
    mods = {
        key: actor[key]
        for key in ("headers", "cookies", "params", "body", "url")
        if key in actor and actor[key] is not None
    }
    full_url = caido_api.full_url_from_components(original, base_components, mods)
    modified = caido_api.apply_modifications(base_components, mods, full_url)
    headers = dict(modified["headers"])
    if actor.get("strip_auth"):
        headers = {k: v for k, v in headers.items() if not _AUTH_HEADER_RE.match(k)}

    rewritten_url, rewritten_headers, rewritten_body = rewrite_registry.apply(
        url=modified["url"],
        headers=headers,
        body=modified["body"],
    )
    connection, raw = caido_api.build_raw_request(
        method=modified["method"],
        url=rewritten_url,
        headers=rewritten_headers,
        body=rewritten_body,
    )
    sent_headers = caido_api.parse_raw_request(raw.decode("utf-8"))["headers"]
    approval_args: dict[str, Any] = {
        "method": modified["method"].upper(),
        "url": rewritten_url,
        "header_names": list(sent_headers),
        "body": rewritten_body[:_CHECKED_BODY_CHARS],
        "body_truncated": len(rewritten_body) > _CHECKED_BODY_CHARS,
    }
    captured_host = str(original.host or "").lower()
    sent = raw.decode("utf-8", errors="replace")
    carried = [
        name
        for name, value in base_components["headers"].items()
        if _CREDENTIAL_HEADER_RE.search(name) and any(secret in sent for secret in _secrets(value))
    ]
    if carried and captured_host and str(connection.host or "").lower() != captured_host:
        approval_args["captured_credentials_sent_to_another_host"] = {
            "headers": carried,
            "captured_from": captured_host,
            "sent_to": str(connection.host or "").lower(),
        }
    _flag_saved_logins(approval_args, sent, str(connection.host or ""))
    return connection, raw, approval_args


def _summarize_comparisons(runs: list[dict[str, Any]]) -> tuple[str | None, list[dict[str, Any]]]:
    baseline = next((r for r in runs if not r.get("blocked")), None)
    if baseline is None:
        return None, runs
    comparisons: list[dict[str, Any]] = []
    for r in runs:
        entry = {k: v for k, v in r.items() if k != "body_preview"}
        if not r.get("blocked") and r["actor"] != baseline["actor"]:
            entry["diff"] = _diff_against_baseline(baseline, r)
        comparisons.append(entry)
    return baseline["actor"], comparisons


@function_tool(strict_mode=False)
async def identity_diff(
    ctx: RunContextWrapper,
    request_id: str,
    actors: list[dict[str, Any]],
) -> str:
    """Replay a captured Caido request across multiple identities and diff responses.

    Use this to systematically test BOLA/IDOR, broken function-level authorization,
    and unauthenticated access by comparing a baseline actor against other roles or
    an unauthenticated (``strip_auth: true``) request.

    Args:
        request_id: ID of the captured Caido request (from ``list_requests``).
        actors: List of actor dicts to replay. Supported keys per actor:

            - ``name`` (str): Label such as ``"baseline"``, ``"user_b"``, or ``"anon"``.
            - ``strip_auth`` (bool): If true, removes Authorization/Cookie/API-key headers.
            - ``headers`` (dict): Headers to add/override for this actor.
            - ``cookies`` (dict): Cookies to add/override for this actor.
            - ``params`` (dict): Query parameters to add/override for this actor.
    """
    if not actors:
        return json.dumps({"success": False, "error": "actors list must not be empty"})

    try:
        async with asyncio.timeout(180):
            client = await _ctx_client(ctx)
            if client is None:
                return _no_client()

            result = await _call(
                client,
                lambda c: caido_api.get_request_with_client(c, request_id, part="request"),
            )
            if result is None or result.request.raw is None:
                return json.dumps(
                    {"success": False, "error": f"Request {request_id} not found"},
                    ensure_ascii=False,
                )

            original = result.request
            base_components = caido_api.parse_raw_request(
                original.raw.decode("utf-8", errors="replace")
            )
            rewrite_registry = get_rewrite_registry(ctx)
            runs: list[dict[str, Any]] = []

            for idx, actor in enumerate(actors):
                actor_name = str(actor.get("name") or f"actor_{idx}")
                connection, raw, approval_args = _prepare_actor_request(
                    original=original,
                    base_components=base_components,
                    actor=actor,
                    rewrite_registry=rewrite_registry,
                )
                blocked = await check_action(ctx, "repeat_request", approval_args)
                if blocked is not None:
                    runs.append({"actor": actor_name, "blocked": True, "error": blocked})
                    continue

                replay = await _call(
                    client,
                    functools.partial(caido_api.replay_send_raw, raw=raw, connection=connection),
                )
                parsed_resp = caido_api.parse_raw_response(replay.get("response_raw")) or {}
                body_text = str(parsed_resp.get("body") or "")
                runs.append(
                    {
                        "actor": actor_name,
                        "status_code": parsed_resp.get("status_code"),
                        "elapsed_ms": replay.get("elapsed_ms"),
                        "body_length": len(body_text),
                        "body_sha256": _body_sha256(body_text),
                        "body_preview": body_text[:4000],
                    }
                )

            baseline_name, comparisons = _summarize_comparisons(runs)
            return json.dumps(
                {
                    "success": True,
                    "request_id": request_id,
                    "baseline": baseline_name,
                    "results": comparisons,
                },
                ensure_ascii=False,
                default=str,
            )
    except TimeoutError:
        return default_tool_timeout_error_message(tool_name="identity_diff", timeout_seconds=180)
    except Exception as exc:  # noqa: BLE001
        return _err("identity_diff", exc)
