"""Just-in-time skills: one in context at a time, and only the part needed.

A skill bigger than the budget is cut into its markdown sections and the ones
matching the agent's query are returned. Earlier skills are swapped for a short
stub in what the model sees, much like paging.
"""

from __future__ import annotations

import re
from typing import Any

from strix.llm import memory


TOOL_NAME = "load_skill"
_HEADING_RE = re.compile(r"(?m)^(?=#{1,3} )")
_UNLOADED = "[skill unloaded to save context; call load_skill again if you need it]"


def _sections(body: str) -> list[str]:
    """``body`` split before each heading, leaving fenced code blocks whole."""
    sections: list[str] = []
    in_fence = False
    for part in _HEADING_RE.split(body):
        if not part:
            continue
        if in_fence:
            sections[-1] += part
        else:
            sections.append(part)
        in_fence ^= part.count("```") % 2 == 1
    return sections


def _title(section: str) -> str:
    return section.split("\n", 1)[0].lstrip("# ").strip()


def select_sections(body: str, query: str, max_bytes: int) -> str:
    """``body`` if it fits, else its opening plus the sections that match ``query``."""
    if len(body.encode()) <= max_bytes:
        return body
    sections = _sections(body)
    # The opening is always shown; then matches, then reading order.
    matches = [i for i in memory.rank(query, sections) if i]
    order = [0, *matches] if matches else list(range(len(sections)))
    chosen: list[int] = []
    # Leave room for the list of what was left out.
    used = 600
    for i in order:
        size = len(sections[i].encode())
        if used + size <= max_bytes:
            chosen.append(i)
            used += size
    if not chosen:
        return body.encode()[:max_bytes].decode(errors="ignore")
    shown = "".join(sections[i] for i in sorted(chosen))
    others = "; ".join(_title(s) for i, s in enumerate(sections) if i not in chosen)
    return (
        f"{shown.rstrip()}\n\nOther sections (call load_skill again with query=<title>): "
        f"{others[:500]}"
    )


def unload_old_skills(items: list[Any], *, keep: int = 1) -> list[Any]:
    """``items`` with every ``load_skill`` result except the newest ``keep`` replaced by a stub."""
    keep = max(keep, 1)
    calls = {
        item.get("call_id")
        for item in items
        if isinstance(item, dict)
        and item.get("type") == "function_call"
        and item.get("name") == TOOL_NAME
    }
    outputs = [
        i
        for i, item in enumerate(items)
        if isinstance(item, dict)
        and item.get("type") == "function_call_output"
        and item.get("call_id") in calls
        # A refused call loaded nothing, so it must not push the last skill out.
        and str(item.get("output", "")).startswith("## Skill:")
    ]
    if len(outputs) <= keep:
        return items
    paged = list(items)
    for i in outputs[:-keep]:
        paged[i] = {**paged[i], "output": _UNLOADED}
    return paged
