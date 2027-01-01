"""MemGPT-style memory tiers for agents whose context window is small.

Core memory is a short list of pinned facts that is copied into every
compaction checkpoint. Archival memory is the history compaction evicted,
searchable with BM25. Both live on disk next to the agent sessions.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections import Counter
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from pathlib import Path


logger = logging.getLogger(__name__)

_CHUNK_CHARS = 1_200
_MAX_PINNED = 20
_MAX_FACT_CHARS = 300
_WORD_RE = re.compile(r"[a-z0-9_]+")

_directories: dict[str, Path] = {}


def register(agent_id: str, directory: Path) -> None:
    _directories[agent_id] = directory


def _path(agent_id: str, kind: str) -> Path | None:
    directory = _directories.get(agent_id)
    if directory is None:
        return None
    return directory / f"{re.sub(r'[^A-Za-z0-9_-]', '_', agent_id)}.{kind}.jsonl"


def _read(agent_id: str, kind: str) -> list[str]:
    path = _path(agent_id, kind)
    if path is None or not path.exists():
        return []
    try:
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    except (OSError, ValueError):
        logger.warning("could not read %s", path, exc_info=True)
        return []


def _append(agent_id: str, kind: str, entries: list[str]) -> bool:
    path = _path(agent_id, kind)
    if path is None or not entries:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.writelines(json.dumps(entry) + "\n" for entry in entries)
    except OSError:
        logger.warning("could not write %s", path, exc_info=True)
        return False
    return True


def pinned(agent_id: str) -> list[str]:
    return _read(agent_id, "core")[-_MAX_PINNED:]


def pin(agent_id: str, fact: str) -> bool:
    fact = " ".join(fact.split())[:_MAX_FACT_CHARS]
    if not fact:
        return False
    if fact in pinned(agent_id):
        return True
    return _append(agent_id, "core", [fact])


def archive(agent_id: str, text: str) -> None:
    chunks: list[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        if current and len(current) + len(line) > _CHUNK_CHARS:
            chunks.append(current)
            current = ""
        rest = line
        while len(rest) > _CHUNK_CHARS:
            chunks.append(rest[:_CHUNK_CHARS])
            rest = rest[_CHUNK_CHARS:]
        current += rest
    if current:
        chunks.append(current)
    _append(agent_id, "archive", chunks)


def rank(query: str, documents: list[str]) -> list[int]:
    """Indexes of the ``documents`` that match ``query``, best first (BM25)."""
    terms = set(_WORD_RE.findall(query.lower()))
    if not documents or not terms:
        return []
    counts = [Counter(_WORD_RE.findall(text.lower())) for text in documents]
    average = sum(sum(doc.values()) for doc in counts) / len(counts) or 1.0
    found = {term: sum(term in doc for doc in counts) for term in terms}

    def score(doc: Counter[str]) -> float:
        length = sum(doc.values())
        total = 0.0
        for term in terms:
            if not doc[term]:
                continue
            idf = math.log(1 + (len(counts) - found[term] + 0.5) / (found[term] + 0.5))
            total += idf * doc[term] * 2.5 / (doc[term] + 1.5 * (0.25 + 0.75 * length / average))
        return total

    ranked = sorted(((score(doc), -i) for i, doc in enumerate(counts)), reverse=True)
    return [-i for value, i in ranked if value > 0]


def search(agent_id: str, query: str, limit: int = 3) -> list[str]:
    """The ``limit`` archived chunks that best match ``query``."""
    chunks = _read(agent_id, "archive")
    return [chunks[i] for i in rank(query, chunks)[:limit]]
