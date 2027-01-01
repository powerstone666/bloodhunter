"""Zero-LLM passive signal detector over tool outputs.

Scans proxy/HTTP/shell outputs for high-signal security primitives (redacted
secret patterns, internal/metadata URL references, permissive CORS, wildcard
cookie scope, weak CSP directives) and records them automatically into the
per-target ``primitives`` table so the Chain Synthesizer can pick them up with
zero extra LLM turns.
"""

from __future__ import annotations

import logging
import re


logger = logging.getLogger(__name__)

# Tuples of (category, summary_label, regex).
_SIGNAL_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "secret_exposure",
        "AWS access key pattern detected (redacted)",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    ),
    (
        "secret_exposure",
        "Google API key (AIza...) pattern detected (redacted)",
        re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b"),
    ),
    (
        "secret_exposure",
        "GitHub token pattern detected (redacted)",
        re.compile(r"\b(?:ghp_[0-9A-Za-z]{36}|github_pat_[0-9A-Za-z_]{22,})\b"),
    ),
    (
        "secret_exposure",
        "Slack token pattern detected (redacted)",
        re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b"),
    ),
    (
        "secret_exposure",
        "Stripe live key pattern detected (redacted)",
        re.compile(r"\bsk_live_[0-9A-Za-z]{20,}\b"),
    ),
    (
        "secret_exposure",
        "Telegram bot token pattern detected (redacted)",
        re.compile(r"\b\d{8,10}:AA[0-9A-Za-z_-]{33}\b"),
    ),
    (
        "secret_exposure",
        "Private key block header detected (redacted)",
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    ),
    (
        "internal_service",
        "Cloud metadata or internal IP reference observed",
        re.compile(
            r"https?://(?:169\.254\.169\.254|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3})[:/]",
            re.IGNORECASE,
        ),
    ),
    (
        "cors_quirk",
        "Wildcard Access-Control-Allow-Origin with credentials enabled",
        re.compile(
            r"access-control-allow-origin:\s*\*.{0,300}access-control-allow-credentials:\s*true",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "wildcard_cookie",
        "Wildcard Domain=. cookie scope observed",
        re.compile(r"set-cookie:[^\r\n]*;\s*domain=\.[a-z0-9.-]+", re.IGNORECASE),
    ),
    (
        "csp_weakness",
        "Permissive CSP script-src directive observed (unsafe-inline/unsafe-eval)",
        re.compile(
            r"content-security-policy:[^\r\n]*script-src[^;\r\n]*(?:unsafe-inline|unsafe-eval)",
            re.IGNORECASE,
        ),
    ),
)

_EXEMPT_TOOLS = frozenset(
    {
        "load_skill",
        "recommend_skills",
        "record_primitive",
        "list_primitives",
        "lookup_standard",
        "search_tool_catalog",
        "view_agent_graph",
        "wait_for_agents",
        "think",
        "list_reports",
        "get_report",
        "create_vulnerability_report",
    }
)

# Deduplicate per (target, category, summary) so repeated responses don't spam.
_SEEN: set[tuple[str, str, str]] = set()


def detect_passive_signals(tool_name: str, text: str) -> list[dict[str, str]]:
    """Return deduplicated passive signal matches for ``text`` (never echoes raw secrets)."""
    if not text or tool_name in _EXEMPT_TOOLS:
        return []
    sample = text[:16000]
    found: list[dict[str, str]] = []
    seen_local: set[tuple[str, str]] = set()
    for category, summary, pattern in _SIGNAL_PATTERNS:
        if pattern.search(sample):
            key = (category, summary)
            if key not in seen_local:
                seen_local.add(key)
                found.append({"category": category, "summary": summary})
    return found


def record_passive_signals(
    tool_name: str,
    text: str,
    *,
    target: str = "",
) -> list[dict[str, str]]:
    """Detect passive signals, persist new ones into ``primitives`` when ``target`` is set."""
    signals = detect_passive_signals(tool_name, text)
    if not signals:
        return []

    new_signals: list[dict[str, str]] = []
    norm_target = (target or "").strip().lower()
    for sig in signals:
        seen_key = (norm_target, sig["category"], sig["summary"])
        if seen_key in _SEEN:
            continue
        _SEEN.add(seen_key)
        new_signals.append(sig)

    if new_signals and norm_target:
        try:
            from strix.tools.knowledge.primitives import save_primitive  # noqa: PLC0415

            for sig in new_signals:
                save_primitive(
                    norm_target,
                    sig["category"],
                    sig["summary"],
                    evidence=f"passive_signal from {tool_name}",
                )
        except Exception:  # noqa: BLE001 - passive capture must never break tool execution
            logger.debug("passive signal persistence failed for %s", tool_name, exc_info=True)
    return new_signals


def append_passive_signal_notice(
    tool_name: str,
    result: str,
    *,
    target: str = "",
) -> str:
    """Append a concise 1-line notice when new passive signals are detected."""
    new_signals = record_passive_signals(tool_name, result, target=target)
    if not new_signals:
        return result
    labels = ", ".join(s["category"] for s in new_signals[:4])
    suffix = " (saved to primitives)" if target else ""
    return f"{result}\n> Passive signal detected: {labels}{suffix}."


def reset_passive_signals() -> None:
    """Clear the deduplication cache (for tests)."""
    _SEEN.clear()
