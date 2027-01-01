"""Batch HTTP/network tampering replay tool for missing-header and request-tamper checks."""

from __future__ import annotations

import asyncio
import functools
import hashlib
import json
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


_PRESET_VARIANTS: dict[str, list[dict[str, Any]]] = {
    "missing_auth": [
        {"name": "strip_all_auth", "strip_auth": True},
    ],
    "missing_csrf": [
        {
            "name": "strip_csrf_and_origin",
            "remove_headers": [
                "X-CSRF-Token",
                "X-XSRF-Token",
                "CSRF-Token",
                "Origin",
                "Referer",
            ],
        },
        {
            "name": "cross_site_origin",
            "headers": {
                "Origin": "https://attacker.invalid",
                "Referer": "https://attacker.invalid/",
            },
        },
    ],
    "host_spoof": [
        {
            "name": "x_forwarded_host",
            "headers": {"X-Forwarded-Host": "attacker.invalid", "X-Host": "attacker.invalid"},
        },
        {
            "name": "x_original_rewrite_url",
            "headers": {"X-Original-URL": "/admin", "X-Rewrite-URL": "/admin"},
        },
        {
            "name": "x_forwarded_for_localhost",
            "headers": {"X-Forwarded-For": "127.0.0.1", "X-Real-IP": "127.0.0.1"},
        },
    ],
    "infra_headers": [
        {
            "name": "debug_and_trace_headers",
            "headers": {
                "X-Debug": "1",
                "Fastly-Debug": "1",
                "X-Akamai-Debug": "1",
                "Pragma": "akamai-x-cache-on, akamai-x-get-true-cache-key",
            },
        },
        {
            "name": "forwarded_proto_and_port",
            "headers": {
                "X-Forwarded-Proto": "http",
                "X-Forwarded-Port": "8080",
                "Forwarded": "for=127.0.0.1;host=localhost;proto=http",
            },
        },
        {
            "name": "internal_client_ip_headers",
            "headers": {
                "True-Client-IP": "127.0.0.1",
                "CF-Connecting-IP": "127.0.0.1",
                "X-Client-IP": "127.0.0.1",
                "X-Cluster-Client-IP": "127.0.0.1",
            },
        },
    ],
    "method_override": [
        {"name": "override_put", "headers": {"X-HTTP-Method-Override": "PUT"}},
        {"name": "override_delete", "headers": {"X-HTTP-Method-Override": "DELETE"}},
    ],
    "content_type": [
        {"name": "ct_text_plain", "headers": {"Content-Type": "text/plain"}},
        {
            "name": "ct_form_urlencoded",
            "headers": {"Content-Type": "application/x-www-form-urlencoded"},
        },
    ],
    "password_reset": [
        {
            "name": "reset_host_poison",
            "headers": {
                "Host": "attacker.invalid",
                "X-Forwarded-Host": "attacker.invalid",
                "X-Host": "attacker.invalid",
                "X-Forwarded-Server": "attacker.invalid",
                "Forwarded": "host=attacker.invalid",
            },
        },
        {
            "name": "reset_origin_referer_poison",
            "headers": {
                "Origin": "https://attacker.invalid",
                "Referer": "https://attacker.invalid/reset",
            },
        },
        {
            "name": "reset_strip_csrf_origin",
            "remove_headers": ["X-CSRF-Token", "X-XSRF-Token", "Origin", "Referer"],
        },
    ],
}


def _body_sha256(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8", errors="replace")).hexdigest()[:16]


def _expand_variants(
    original_method: str,
    presets: list[str] | None,
    custom_variants: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    expanded: list[dict[str, Any]] = []
    for preset in presets or []:
        key = preset.strip().lower()
        if key == "verb_tamper":
            expanded.extend(
                {"name": f"verb_{verb.lower()}", "method": verb}
                for verb in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
                if verb != original_method.upper()
            )
        elif key in _PRESET_VARIANTS:
            expanded.extend(dict(item) for item in _PRESET_VARIANTS[key])
    for idx, item in enumerate(custom_variants or []):
        if isinstance(item, dict):
            entry = dict(item)
            entry.setdefault("name", f"custom_{idx + 1}")
            expanded.append(entry)
    return expanded


def _prepare_variant(
    *,
    original: Any,
    base_components: dict[str, Any],
    entry: dict[str, Any],
    registry: Any,
) -> tuple[str, Any, bytes, dict[str, Any]]:
    name = str(entry.get("name") or "variant")
    mods = {k: v for k, v in entry.items() if k != "name"}
    full_url = caido_api.full_url_from_components(original, base_components, mods)
    modified = caido_api.apply_modifications(base_components, mods, full_url)
    rewritten_url, rewritten_headers, rewritten_body = registry.apply(
        url=modified["url"],
        headers=modified["headers"],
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
        "variant": name,
        "method": modified["method"].upper(),
        "url": rewritten_url,
        "header_names": list(sent_headers),
        "body": rewritten_body[:_CHECKED_BODY_CHARS],
        "body_truncated": len(rewritten_body) > _CHECKED_BODY_CHARS,
    }
    captured_host = str(original.host or "").lower()
    sent = raw.decode("utf-8", errors="replace")
    carried = [
        h
        for h, v in base_components["headers"].items()
        if _CREDENTIAL_HEADER_RE.search(h) and any(secret in sent for secret in _secrets(v))
    ]
    dest_host = str(connection.host or "").lower()
    if carried and captured_host and dest_host != captured_host:
        approval_args["captured_credentials_sent_to_another_host"] = {
            "headers": carried,
            "captured_from": captured_host,
            "sent_to": dest_host,
        }
    _flag_saved_logins(approval_args, sent, dest_host)
    return name, connection, raw, approval_args


def _attach_diffs(results: list[dict[str, Any]]) -> dict[str, Any] | None:
    baseline = next((r for r in results if not r.get("blocked")), None)
    if baseline is None:
        return None
    base_headers = {k.lower(): (k, v) for k, v in (baseline.get("response_headers") or {}).items()}
    for r in results:
        if r is baseline or r.get("blocked"):
            continue
        r["same_status"] = r["status_code"] == baseline["status_code"]
        r["same_body_hash"] = r["body_sha256"] == baseline["body_sha256"]
        r["length_delta"] = r["body_length"] - baseline["body_length"]
        cand_headers = r.get("response_headers") or {}
        changed_headers: dict[str, Any] = {}
        for k, v in cand_headers.items():
            prev = base_headers.get(k.lower())
            if prev is None or prev[1] != v:
                changed_headers[k] = v
        if changed_headers:
            r["headers_changed"] = changed_headers
    return baseline


@function_tool(strict_mode=False)
async def replay_tamper_suite(
    ctx: RunContextWrapper,
    request_id: str,
    presets: list[str] | None = None,
    variants: list[dict[str, Any]] | None = None,
    include_baseline: bool = True,
) -> str:
    """Replay a captured request across missing-header and tampered-request variants.

    Runs the baseline request (optional) plus each preset or custom modification
    against Caido and returns a side-by-side status/body diff so missed headers,
    method-tampering bypasses, and host-header issues stand out immediately.

    Args:
        request_id: ID of the captured request (from ``list_requests``).
        presets: Built-in tamper suites to run. Supported values:
            ``missing_auth``, ``missing_csrf``, ``host_spoof``,
            ``infra_headers``, ``method_override``, ``verb_tamper``,
            ``content_type``, ``password_reset``.
        variants: Custom modification dicts (each supports ``name`` plus any
            ``repeat_request`` modification keys like ``method``, ``headers``,
            ``remove_headers``, ``params``, ``remove_params``, ``cookies``,
            ``remove_cookies``, ``body``, ``json_patch``, ``strip_auth``).
        include_baseline: Whether to replay the unmodified request first as a baseline.
    """
    if not presets and not variants:
        return json.dumps(
            {
                "success": False,
                "error": "Provide at least one preset or custom variant to replay.",
                "available_presets": [*sorted(_PRESET_VARIANTS), "verb_tamper"],
            },
            ensure_ascii=False,
        )

    async def _run_suite() -> str:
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
        expanded = _expand_variants(base_components["method"], presets, variants)
        if not expanded:
            return json.dumps(
                {
                    "success": False,
                    "error": "No valid variants resolved from presets/variants.",
                },
                ensure_ascii=False,
            )

        plan = ([{"name": "baseline"}] if include_baseline else []) + expanded
        registry = get_rewrite_registry(ctx)
        prepared = [
            _prepare_variant(
                original=original,
                base_components=base_components,
                entry=entry,
                registry=registry,
            )
            for entry in plan
        ]

        results: list[dict[str, Any]] = []
        for name, connection, raw, approval_args in prepared:
            blocked = await check_action(ctx, "replay_tamper_suite", approval_args)
            if blocked is not None:
                results.append({"variant": name, "blocked": True, "detail": json.loads(blocked)})
                continue
            replay = await _call(
                client,
                functools.partial(caido_api.replay_send_raw, raw=raw, connection=connection),
            )
            resp = caido_api.parse_raw_response(replay.get("response_raw")) or {}
            body_text = str(resp.get("body") or "")
            resp_headers = resp.get("headers") if isinstance(resp.get("headers"), dict) else {}
            results.append(
                {
                    "variant": name,
                    "status_code": resp.get("status_code"),
                    "elapsed_ms": replay.get("elapsed_ms"),
                    "body_length": len(body_text),
                    "body_sha256": _body_sha256(body_text),
                    "response_headers": resp_headers,
                    "body_preview": body_text[:400],
                }
            )

        baseline = _attach_diffs(results)
        return json.dumps(
            {
                "success": True,
                "request_id": request_id,
                "baseline_variant": baseline["variant"] if baseline else None,
                "results": results,
            },
            ensure_ascii=False,
            default=str,
        )

    try:
        async with asyncio.timeout(180):
            return await _run_suite()
    except TimeoutError:
        return default_tool_timeout_error_message(
            tool_name="replay_tamper_suite", timeout_seconds=180
        )
    except Exception as exc:  # noqa: BLE001
        return _err("replay_tamper_suite", exc)
