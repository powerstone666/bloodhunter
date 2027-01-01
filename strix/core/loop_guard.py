"""Deterministic per-agent repeated-call loop guard.

Prevents stuck workers (especially smaller local models) from executing the
exact same tool call over and over instead of pivoting or escalating.
"""

from __future__ import annotations

import hashlib
import json
from collections import deque


MAX_IDENTICAL_CALLS = 3
_WINDOW_SIZE = 24

# Tools that are legitimately polled or called repeatedly with identical arguments.
EXEMPT_TOOLS: frozenset[str] = frozenset(
    {
        "wait_for_agents",
        "wait_for_user",
        "view_agent_graph",
        "poll_oob_interactions",
        "list_requests",
        "list_notes",
        "list_reports",
        "list_coverage",
        "list_auth_sessions",
        "list_mcps",
        "get_target_graph",
        "get_threat_model",
        "get_subdomain_tracker",
        "think",
        "write_stdin",
        "agent_finish",
        "finish_scan",
        "stop_agent",
        "send_message_to_agent",
    }
)

_HISTORY: dict[str, deque[tuple[str, str]]] = {}


def _fingerprint(raw_input: str) -> str:
    """Normalize JSON args so key order differences don't bypass the guard."""
    text = (raw_input or "").strip()
    try:
        canonical = json.dumps(json.loads(text), sort_keys=True, separators=(",", ":"))
    except (json.JSONDecodeError, TypeError):
        canonical = text
    return hashlib.sha256(canonical.encode("utf-8", errors="ignore")).hexdigest()[:16]


def check_loop_guard(agent_id: str | None, tool_name: str, raw_input: str) -> str | None:
    """Return a refusal message if ``(tool_name, raw_input)`` hit the repeat cap, else ``None``."""
    if not agent_id or tool_name in EXEMPT_TOOLS:
        return None
    fp = _fingerprint(raw_input)
    key = (tool_name, fp)
    history = _HISTORY.setdefault(agent_id, deque(maxlen=_WINDOW_SIZE))
    count = sum(1 for entry in history if entry == key)
    if count >= MAX_IDENTICAL_CALLS:
        return (
            f"Loop guard triggered: you already ran `{tool_name}` with the exact same arguments "
            f"{count} times. Stop retrying this identical call. Record `blocked:<surface>` via "
            "`record_target_fact` if stuck, then pivot to a different lead, escalate via "
            "`send_message_to_agent`, or call `agent_finish`."
        )
    history.append(key)
    return None


def reset_loop_guard(agent_id: str | None = None) -> None:
    """Clear recorded call history for one agent (or all agents in tests)."""
    if agent_id is None:
        _HISTORY.clear()
    else:
        _HISTORY.pop(agent_id, None)
