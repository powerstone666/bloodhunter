"""Offline lookup across embedded OWASP WSTG, MITRE ATT&CK, and CWE datasets."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from agents import RunContextWrapper, function_tool


_DATA_DIR = Path(__file__).parent / "data"
_SOURCES = ("wstg", "attack", "cwe")


@lru_cache(maxsize=4)
def _load_dataset(source: str) -> list[dict[str, Any]]:
    if source not in _SOURCES:
        return []
    path = _DATA_DIR / f"{source}.json"
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        entries = raw.get("entries") if isinstance(raw, dict) else []
        return [e for e in (entries or []) if isinstance(e, dict)]
    except (OSError, json.JSONDecodeError):
        return []


def search_standards(
    query: str,
    *,
    source: str = "all",
    limit: int = 5,
) -> dict[str, Any]:
    """Search OWASP WSTG, MITRE ATT&CK, and CWE entries by ID or keywords."""
    q = (query or "").strip().lower()
    if not q:
        return {"success": False, "error": "query is required", "results": []}

    norm_source = (source or "all").strip().lower()
    targets = _SOURCES if norm_source == "all" else (norm_source,)
    if any(t not in _SOURCES for t in targets):
        return {
            "success": False,
            "error": f"source must be one of: all, {', '.join(_SOURCES)}",
            "results": [],
        }

    tokens = [tok for tok in q.replace("-", " ").split() if tok]
    bounded = max(1, min(int(limit or 5), 25))
    scored: list[tuple[int, dict[str, Any]]] = []

    for src in targets:
        for entry in _load_dataset(src):
            eid = str(entry.get("id") or "")
            name = str(entry.get("name") or "")
            desc = str(entry.get("description") or "")
            cats = " ".join(str(c) for c in (entry.get("category") or []))
            hay_id = eid.lower()
            hay_name = name.lower()
            hay_all = f"{hay_id} {hay_name} {cats.lower()} {desc.lower()}"

            score = 0
            if hay_id == q:
                score += 100
            elif q in hay_id:
                score += 40
            if q in hay_name:
                score += 20
            for tok in tokens:
                if tok in hay_name:
                    score += 6
                elif tok in hay_all:
                    score += 2
            if score > 0:
                scored.append(
                    (
                        score,
                        {
                            "source": src,
                            "id": eid,
                            "name": name,
                            "category": entry.get("category") or [],
                            "description": desc[:400],
                            "url": entry.get("url") or "",
                        },
                    )
                )

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return {
        "success": True,
        "query": query,
        "source": norm_source,
        "count": min(len(scored), bounded),
        "results": [item for _, item in scored[:bounded]],
    }


@function_tool
def lookup_standard(
    ctx: RunContextWrapper,
    query: str,
    source: str = "all",
    limit: int = 5,
) -> dict[str, Any]:
    """Look up OWASP WSTG, MITRE ATT&CK, or CWE guidance offline by ID or keyword.

    Examples: ``"WSTG-APIT-02"``, ``"SAML"``, ``"CWE-918"``, ``"presigned"``.
    """
    _ = ctx
    return search_standards(query, source=source, limit=limit)
