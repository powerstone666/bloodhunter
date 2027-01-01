"""Deterministic harness helpers that make small/local models far more effective.

Provides:
- Actionable 1-line next-step hints on common tool failures (403/WAF, command not
  found, timeout, connection refused) so weak models pivot instead of stalling.
- Signal-driven next-check hints on ``identity_diff`` and ``replay_tamper_suite``.
- Self-correcting validation error formatting with required-field skeletons and a
  concise CVSS enum guide for ``create_vulnerability_report``.
"""

from __future__ import annotations

import json
import re
from typing import Any


_CVSS_GUIDE = (
    "cvss_breakdown keys: attack_vector(N/A/L/P), attack_complexity(L/H), "
    "privileges_required(N/L/H), user_interaction(N/R), scope(U/C), "
    "confidentiality(N/L/H), integrity(N/L/H), availability(N/L/H)"
)

_FAILURE_HINTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"command not found|no such file or directory.*bin/", re.IGNORECASE),
        (
            "Tool missing in container — use python3/curl, check PATH (/root/go/bin), "
            "or load a matching skill."
        ),
    ),
    (
        re.compile(
            r"(?:cf-ray|cloudflare).{0,200}(?:403|blocked|challenge)|just a moment",
            re.IGNORECASE | re.DOTALL,
        ),
        (
            "WAF/Cloudflare block detected — do NOT brute-force bypasses. "
            "Record `blocked:<surface>` via `record_target_fact` and escalate "
            "via `send_message_to_agent` or call `agent_finish`."
        ),
    ),
    (
        re.compile(r"captcha|recaptcha|hcaptcha|turnstile", re.IGNORECASE),
        (
            "CAPTCHA gate detected — stop retrying this endpoint, "
            "record `blocked:<surface>`, and escalate to parent or pivot."
        ),
    ),
    (
        re.compile(r"connection refused|failed to connect", re.IGNORECASE),
        "Port/service unreachable — verify host/port with httpx/naabu before retrying.",
    ),
    (
        re.compile(
            r"name or service not known|could not resolve host|"
            r"temporary failure in name resolution",
            re.IGNORECASE,
        ),
        "DNS lookup failed — confirm the hostname with `dnsx` or check for a typo.",
    ),
    (
        re.compile(r"timed out|timeoutexpired|deadline exceeded", re.IGNORECASE),
        (
            "Request/command timed out — narrow scope, add `--max-time 15`, "
            "or run long jobs in the background."
        ),
    ),
    (
        re.compile(r"<title>\s*Caido\s*</title>|^Caido\s*$", re.IGNORECASE | re.MULTILINE),
        (
            "Caido proxy error page — the upstream timed out, reset, or rejected "
            "the request through the proxy. Test direct once "
            "(`curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 15 <url>`) "
            "instead of retrying `agent-browser open` on the same URL."
        ),
    ),
)

_HINT_EXEMPT_TOOLS = frozenset(
    {"load_skill", "recommend_skills", "view_agent_graph", "wait_for_agents", "think"}
)


def append_actionable_hint(tool_name: str, result: str) -> str:
    """Append a concise 1-line deterministic hint for common failures or strong signals."""
    if not result or tool_name in _HINT_EXEMPT_TOOLS or "\n> Hint:" in result:
        return result

    # Signal-driven next-step recipes for structured proxy tools.
    if tool_name == "identity_diff":
        try:
            data = json.loads(result)
            if isinstance(data, dict) and (data.get("potential_authz_issue") or data.get("diffs")):
                return (
                    f"{result}\n> Hint: Authz differential detected — confirm data ownership, "
                    "capture a minimal read-only PoC, and file via `create_vulnerability_report`."
                )
        except (json.JSONDecodeError, TypeError):
            pass
    elif tool_name == "replay_tamper_suite":
        try:
            data = json.loads(result)
            if isinstance(data, dict) and (
                data.get("interesting") or data.get("headers_changed") or data.get("anomalies")
            ):
                return (
                    f"{result}\n> Hint: Tamper signal detected — inspect status/headers "
                    "and follow up with `repeat_request` or "
                    "`load_skill(['internal_surface_pivoting'])`."
                )
        except (json.JSONDecodeError, TypeError):
            pass

    snippet = result[:4000]
    for pattern, hint in _FAILURE_HINTS:
        if pattern.search(snippet):
            return f"{result}\n> Hint: {hint}"
    return result


def format_smart_validation_error(
    tool_name: str,
    errors: list[dict[str, Any]],
    schema: dict[str, Any] | None = None,
) -> str:
    """Format Pydantic errors with required-field guidance (and CVSS enums for reporting)."""
    parts: list[str] = []
    for err in errors:
        loc = ".".join(str(x) for x in err.get("loc", ()))
        msg = err.get("msg", "invalid")
        parts.append(f"{loc}: {msg}" if loc else msg)
    lines = [f"{tool_name}: invalid arguments — " + "; ".join(parts)]

    if isinstance(schema, dict):
        required = [r for r in (schema.get("required") or []) if isinstance(r, str)]
        if required:
            raw_props = schema.get("properties")
            props = raw_props if isinstance(raw_props, dict) else {}
            example = ", ".join(
                f'"{k}": <{props.get(k, {}).get("type", "value")}>' for k in required[:10]
            )
            lines.append(f"Required fields: {{{example}}}")

    if tool_name == "create_vulnerability_report":
        lines.append(_CVSS_GUIDE)
    return "\n".join(lines)
