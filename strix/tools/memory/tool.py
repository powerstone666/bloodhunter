"""Agent memory (``remember`` / ``recall``) and cross-run finding search."""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any

from agents import RunContextWrapper, function_tool

from strix.core.inputs import build_scope_context
from strix.core.paths import runs_base_dir
from strix.llm import memory
from strix.tools.scope import authorized_values, covers


if TYPE_CHECKING:
    from pathlib import Path


_SEVERITY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


def _agent_id(ctx: RunContextWrapper) -> str:
    context = ctx.context if isinstance(ctx.context, dict) else {}
    return str(context.get("agent_id") or "")


def _run_target_values(vuln_file: Path) -> list[str]:
    """Targets the user gave the run that produced ``vuln_file``."""
    try:
        record = json.loads(vuln_file.with_name("run.json").read_text(encoding="utf-8"))
        scope = build_scope_context({"targets": record.get("targets_info")})
    except (OSError, ValueError, AttributeError, TypeError):
        return []
    return [str(t["value"]) for t in scope["authorized_targets"] if t["value"]]


def _search_past_findings_impl(
    query: str,
    target: str = "",
    limit: int = 10,
    runs_dir: Path | None = None,
    scope: list[str] | None = None,
) -> dict[str, Any]:
    tokens = [tok.lower() for tok in (query or "").split() if tok.strip()]
    if not tokens:
        return {"success": False, "error": "query cannot be empty."}

    base = runs_dir or runs_base_dir()
    # No known scope means nothing can be shown to belong to this engagement.
    if not scope or not base.is_dir():
        return {"success": True, "count": 0, "matches": []}

    target_filter = (target or "").strip().lower()
    cap = max(1, min(int(limit), 25))
    scored: list[tuple[tuple[int, int], dict[str, Any]]] = []

    for vuln_file in base.glob("*/vulnerabilities.json"):
        past_targets = _run_target_values(vuln_file)
        if not any(covers(current, past) for current in scope for past in past_targets):
            continue
        try:
            items = json.loads(vuln_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(items, list):
            continue
        run_name = vuln_file.parent.name
        for item in items:
            if not isinstance(item, dict):
                continue
            item_target = str(item.get("target") or "")
            if target_filter and target_filter not in item_target.lower():
                continue
            haystack = " ".join(
                str(item.get(field) or "")
                for field in ("title", "target", "endpoint", "description", "poc", "severity")
            ).lower()
            hits = sum(1 for tok in tokens if tok in haystack)
            if hits == 0:
                continue
            sev = str(item.get("severity") or "low").lower()
            score = (hits, _SEVERITY_RANK.get(sev, 0))
            scored.append(
                (
                    score,
                    {
                        "run": run_name,
                        "title": str(item.get("title") or ""),
                        "severity": sev,
                        "target": item_target,
                        "endpoint": str(item.get("endpoint") or ""),
                        "summary": str(item.get("description") or "")[:240],
                    },
                )
            )

    scored.sort(key=lambda pair: pair[0], reverse=True)
    matches = [entry for _, entry in scored[:cap]]
    return {"success": True, "count": len(matches), "matches": matches}


@function_tool(timeout=10)
async def remember(ctx: RunContextWrapper, fact: str) -> str:
    """Pin a short fact (credential, endpoint, finding) so it survives compaction.

    Args:
        fact: One line, under 300 characters.
    """
    return json.dumps({"success": memory.pin(_agent_id(ctx), fact)})


@function_tool(timeout=10)
async def recall(ctx: RunContextWrapper, query: str) -> str:
    """Search older history that was compacted out of your context.

    Args:
        query: Keywords to look for, such as a path, parameter or tool name.
    """
    matches = memory.search(_agent_id(ctx), query)
    return "\n---\n".join(matches) if matches else "No archived history matches."


@function_tool(timeout=15)
async def recall_past_findings(
    ctx: RunContextWrapper,
    query: str,
    target: str = "",
    limit: int = 10,
) -> str:
    """Search confirmed findings from previous scans of this scan's targets.

    Use this to recall prior PoCs and vulnerable endpoints found on earlier runs
    of the same targets. Runs against other targets are never returned.

    Args:
        query: Space-separated keywords (e.g. ``"jwt idor"`` or ``"actuator"``).
        target: Optional target substring filter (e.g. ``"cult.fit"``).
        limit: Maximum number of matching findings to return (1-25, default 10).
    """
    scope = authorized_values(ctx)
    return json.dumps(
        await asyncio.to_thread(_search_past_findings_impl, query, target, limit, scope=scope),
        ensure_ascii=False,
        default=str,
    )
