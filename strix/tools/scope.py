"""Keeps stored knowledge from crossing between scan targets."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from strix.tools.threat_model.tools import _normalize_git_remote, _target_identity


if TYPE_CHECKING:
    from agents import RunContextWrapper


CODE_HOSTS = frozenset({"github.com", "gitlab.com", "bitbucket.org", "dev.azure.com"})
_SCP_REMOTE = re.compile(r"^[^@/]+@[^:/]+:")


def _identity(target: str) -> str:
    # ``git@host:org/repo`` is not a URL, and the URL parser rejects it.
    if _SCP_REMOTE.match(target):
        return _normalize_git_remote(target)
    return _target_identity(target)


def covers(current: str, other: str) -> bool:
    """Whether a scan of ``current`` may see what is stored about ``other``."""
    try:
        current_id, other_id = _identity(current), _identity(other)
    except ValueError:
        return False
    if current_id == other_id:
        return True
    # Web targets: same host and port whatever the path, or a subdomain. A path
    # on a code host names a repository, so those must match exactly (above).
    current_host, _, current_port = current_id.partition("/")[0].partition(":")
    other_host, _, other_port = other_id.partition("/")[0].partition(":")
    if not current_host or current_host in CODE_HOSTS:
        return False
    if current_host == other_host:
        return current_port == other_port
    return other_host.endswith(f".{current_host}")


def authorized_values(ctx: RunContextWrapper) -> list[str]:
    context = ctx.context if isinstance(ctx.context, dict) else {}
    return list(context.get("authorized_target_values") or [])


def scope_error(ctx: RunContextWrapper, target: str) -> str | None:
    """Why ``target`` is off limits to this scan, or ``None`` if it is in scope."""
    scope = authorized_values(ctx)
    if any(covers(current, target) for current in scope):
        return None
    allowed = ", ".join(scope) or "none (this scan has no target)"
    return f"{target!r} is not a target of this scan. Use one of: {allowed}"
