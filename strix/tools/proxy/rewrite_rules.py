"""Per-run HTTP proxy rewrite rules (match-and-replace / tamper hooks) for Strix."""

from __future__ import annotations

import os
import re
import secrets
import threading
from dataclasses import asdict, dataclass
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from agents import RunContextWrapper, function_tool

from strix.tools.nullish import clean_optional


REWRITE_REGISTRY_CONTEXT_KEY = "rewrite_rules"
ENV_USER_AGENT = "STRIX_USER_AGENT"

RewriteTarget = Literal["header", "query", "body", "path"]
RewriteAction = Literal["set", "remove", "replace"]
_MAX_RULES = 128


@dataclass(slots=True)
class RewriteRule:
    """One active request rewrite rule applied to outbound replayed requests."""

    id: str
    name: str
    target: RewriteTarget
    action: RewriteAction
    key: str
    value: str | None = None
    host_pattern: str | None = None
    path_pattern: str | None = None
    enabled: bool = True


class RewriteRuleRegistry:
    """Thread-safe per-run registry of outbound request rewrite rules."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._rules: list[RewriteRule] = []

    @classmethod
    def from_env(cls) -> RewriteRuleRegistry:
        """Create a registry pre-seeded with ``STRIX_USER_AGENT`` if configured."""
        registry = cls()
        ua = os.environ.get(ENV_USER_AGENT, "").strip()
        if ua:
            registry.add_rule(
                name="global-user-agent",
                target="header",
                action="set",
                key="User-Agent",
                value=ua,
            )
        return registry

    def add_rule(
        self,
        *,
        name: str,
        target: RewriteTarget,
        action: RewriteAction,
        key: str,
        value: str | None = None,
        host_pattern: str | None = None,
        path_pattern: str | None = None,
    ) -> RewriteRule:
        if target not in {"header", "query", "body", "path"}:
            raise ValueError(f"Unsupported rewrite target: {target!r}")
        if action not in {"set", "remove", "replace"}:
            raise ValueError(f"Unsupported rewrite action: {action!r}")
        if action in {"set", "replace"} and value is None:
            raise ValueError(f"Rewrite action {action!r} requires a non-null 'value'")
        with self._lock:
            if len(self._rules) >= _MAX_RULES:
                raise RuntimeError(f"Rewrite rule limit reached ({_MAX_RULES})")
            rule = RewriteRule(
                id=f"rw_{secrets.token_hex(4)}",
                name=name.strip() or "rule",
                target=target,
                action=action,
                key=key,
                value=value,
                host_pattern=host_pattern,
                path_pattern=path_pattern,
            )
            self._rules.append(rule)
            return rule

    def remove_rule(self, rule_id: str) -> bool:
        with self._lock:
            before = len(self._rules)
            self._rules = [r for r in self._rules if r.id != rule_id]
            return len(self._rules) < before

    def list_rules(self) -> list[dict[str, Any]]:
        with self._lock:
            return [asdict(r) for r in self._rules]

    def apply(
        self,
        *,
        url: str,
        headers: dict[str, str],
        body: str,
    ) -> tuple[str, dict[str, str], str]:
        """Apply all matching enabled rules to ``(url, headers, body)``."""
        with self._lock:
            rules = [r for r in self._rules if r.enabled]
        if not rules:
            return url, headers, body

        new_url = url
        new_headers = dict(headers)
        new_body = body

        for rule in rules:
            parsed = urlsplit(new_url)
            host = (parsed.hostname or "").lower()
            if rule.host_pattern and not re.search(rule.host_pattern, host, re.IGNORECASE):
                continue
            if rule.path_pattern and not re.search(rule.path_pattern, parsed.path or "/"):
                continue

            if rule.target == "header":
                new_headers = _apply_header_rule(new_headers, rule)
            elif rule.target == "query":
                new_url = _apply_query_rule(new_url, rule)
            elif rule.target == "body":
                new_body = _apply_text_rule(new_body, rule)
            elif rule.target == "path":
                new_path = _apply_text_rule(parsed.path or "/", rule)
                new_url = urlunsplit(
                    (parsed.scheme, parsed.netloc, new_path, parsed.query, parsed.fragment)
                )

        return new_url, new_headers, new_body


def _apply_header_rule(headers: dict[str, str], rule: RewriteRule) -> dict[str, str]:
    target_key = rule.key.lower()
    updated = {k: v for k, v in headers.items() if k.lower() != target_key}
    if rule.action == "remove":
        return updated
    if rule.action == "set":
        updated[rule.key] = rule.value or ""
        return updated
    # replace
    for k, v in headers.items():
        if k.lower() == target_key:
            val = rule.value or ""
            updated[k] = v.replace(rule.key, val) if rule.key in v else val
            return updated
    return headers


def _apply_query_rule(url: str, rule: RewriteRule) -> str:
    parsed = urlsplit(url)
    pairs = parse_qsl(parsed.query, keep_blank_values=True)
    if rule.action == "remove":
        filtered = [(k, v) for k, v in pairs if k != rule.key]
    elif rule.action == "set":
        filtered = [(k, v) for k, v in pairs if k != rule.key]
        filtered.append((rule.key, rule.value or ""))
    else:
        filtered = [
            (k, v.replace(rule.key, rule.value or "") if k == rule.key else v)
            for k, v in pairs
        ]
    return urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, urlencode(filtered), parsed.fragment)
    )


def _apply_text_rule(text: str, rule: RewriteRule) -> str:
    if rule.action == "remove":
        return text.replace(rule.key, "")
    if rule.action == "set":
        return rule.value or ""
    return text.replace(rule.key, rule.value or "")


_FALLBACK_REGISTRY = RewriteRuleRegistry()


def get_rewrite_registry(ctx: RunContextWrapper) -> RewriteRuleRegistry:
    """Return the per-run ``RewriteRuleRegistry`` from context (or process fallback)."""
    inner = ctx.context if isinstance(ctx.context, dict) else {}
    registry = inner.get(REWRITE_REGISTRY_CONTEXT_KEY)
    if isinstance(registry, RewriteRuleRegistry):
        return registry
    return _FALLBACK_REGISTRY


@function_tool
def add_rewrite_rule(
    ctx: RunContextWrapper,
    name: str,
    target: RewriteTarget,
    action: RewriteAction,
    key: str,
    value: str | None = None,
    host_pattern: str | None = None,
    path_pattern: str | None = None,
) -> dict[str, Any]:
    """Register a session-scoped HTTP rewrite rule applied to replayed requests.

    Args:
        name: Descriptive name for this rule (e.g. "inject-tenant-header").
        target: Part of the request to modify: ``header``, ``query``, ``body``, or ``path``.
        action: Operation: ``set``, ``remove``, or ``replace``.
        key: Header name, query parameter name, or substring to match.
        value: New value or replacement string (required for ``set`` and ``replace``).
        host_pattern: Optional regex restricting the rule to matching hosts.
        path_pattern: Optional regex restricting the rule to matching URL paths.
    """
    registry = get_rewrite_registry(ctx)
    rule = registry.add_rule(
        name=name,
        target=target,
        action=action,
        key=key,
        value=clean_optional(value),
        host_pattern=clean_optional(host_pattern),
        path_pattern=clean_optional(path_pattern),
    )
    return {"success": True, "rule": asdict(rule)}


@function_tool
def list_rewrite_rules(ctx: RunContextWrapper) -> dict[str, Any]:
    """List all active HTTP rewrite rules in the current run.

    Args:
        ctx: Run context wrapper.
    """
    rules = get_rewrite_registry(ctx).list_rules()
    return {"success": True, "count": len(rules), "rules": rules}


@function_tool
def remove_rewrite_rule(ctx: RunContextWrapper, rule_id: str) -> dict[str, Any]:
    """Remove an HTTP rewrite rule by its ``rw_...`` ID.

    Args:
        rule_id: The ID returned by ``add_rewrite_rule`` or ``list_rewrite_rules``.
    """
    removed = get_rewrite_registry(ctx).remove_rule(rule_id.strip())
    return {"success": removed, "rule_id": rule_id}
