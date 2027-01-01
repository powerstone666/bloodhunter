"""SQLite-backed per-target dual-graph (asset + exploration) knowledge store."""

from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from agents import RunContextWrapper, function_tool

from strix.tools.nullish import clean_optional
from strix.tools.scope import CODE_HOSTS, scope_error


ENV_KNOWLEDGE_DIR = "STRIX_KNOWLEDGE_DIR"

KnowledgeCategory = Literal[
    "endpoint",
    "technology",
    "auth_role",
    "hypothesis",
    "finding",
    "control",
    "asset",
]
KnowledgeStatus = Literal["observed", "open", "verified", "ruled_out"]
ChainConfidence = Literal["low", "medium", "high"]

_VALID_CATEGORIES = frozenset(
    {"endpoint", "technology", "auth_role", "hypothesis", "finding", "control", "asset"}
)
_VALID_STATUSES = frozenset({"observed", "open", "verified", "ruled_out"})
_VALID_CONFIDENCE = frozenset({"low", "medium", "high"})
_LOCK = threading.RLock()


def _knowledge_dir() -> Path:
    override = os.environ.get(ENV_KNOWLEDGE_DIR, "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".strix" / "targets"


def normalize_target_key(raw_target: str) -> str:
    """Normalize a URL, host, or identifier into a safe per-target DB stem."""
    cleaned = raw_target.strip().lower()
    if "://" in cleaned:
        parsed = urlsplit(cleaned)
        cleaned = parsed.netloc or parsed.path or cleaned
        if parsed.hostname in CODE_HOSTS:
            cleaned += parsed.path.rstrip("/").removesuffix(".git")
    cleaned = re.sub(r"[^a-z0-9._-]+", "_", cleaned).strip("._-")
    return cleaned[:120] or "default"


def db_path_for(target: str) -> Path:
    """Return the SQLite database path for ``target``."""
    return _knowledge_dir() / f"{normalize_target_key(target)}.db"


def connect_db(db_path: Path) -> sqlite3.Connection:
    """Open (and initialize if needed) the per-target dual-graph SQLite database."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS facts (
            id TEXT PRIMARY KEY,
            target TEXT NOT NULL,
            category TEXT NOT NULL,
            subject TEXT NOT NULL,
            value TEXT NOT NULL,
            status TEXT NOT NULL,
            evidence TEXT,
            updated_at TEXT NOT NULL,
            UNIQUE(target, category, subject)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS edges (
            id TEXT PRIMARY KEY,
            target TEXT NOT NULL,
            source_id TEXT NOT NULL,
            relation TEXT NOT NULL,
            target_id TEXT NOT NULL,
            evidence TEXT,
            updated_at TEXT NOT NULL,
            UNIQUE(target, source_id, relation, target_id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS attack_chains (
            id TEXT PRIMARY KEY,
            target TEXT NOT NULL,
            title TEXT NOT NULL,
            steps_json TEXT NOT NULL,
            status TEXT NOT NULL,
            confidence TEXT NOT NULL,
            evidence TEXT,
            updated_at TEXT NOT NULL,
            UNIQUE(target, title)
        )
        """
    )
    return conn


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit]


@function_tool
def record_target_fact(
    ctx: RunContextWrapper,
    target: str,
    category: KnowledgeCategory,
    subject: str,
    value: str,
    status: KnowledgeStatus = "observed",
    evidence: str | None = None,
) -> dict[str, Any]:
    """Persist a target fact across scans (endpoints, tech stack, roles, hypotheses).

    Upserts on ``(target, category, subject)`` so repeat scans refine existing
    knowledge instead of creating duplicates.

    Args:
        target: Target host, domain, or identifier (e.g. "example.com").
        category: One of ``endpoint``, ``technology``, ``auth_role``, ``hypothesis``,
            ``finding``, ``control``, or ``asset``.
        subject: Short key for the fact (e.g. "POST /api/v1/users" or "waf").
        value: Fact details (never store raw credentials or secrets).
        status: One of ``observed``, ``open``, ``verified``, or ``ruled_out``.
        evidence: Optional short reference or command/request ID supporting the fact.
    """
    if error := scope_error(ctx, target):
        return {"success": False, "error": error}
    if category not in _VALID_CATEGORIES:
        return {"success": False, "error": f"Invalid category: {category!r}"}
    if status not in _VALID_STATUSES:
        return {"success": False, "error": f"Invalid status: {status!r}"}

    norm_target = normalize_target_key(target)
    norm_subject = _truncate(subject.strip(), 256)
    norm_value = _truncate(value.strip(), 2000)
    norm_evidence = _truncate(clean_optional(evidence) or "", 1000) or None
    now = datetime.now(UTC).isoformat()
    fact_id = f"fact_{secrets.token_hex(6)}"

    with _LOCK, connect_db(db_path_for(target)) as conn:
        conn.execute(
            """
            INSERT INTO facts (id, target, category, subject, value, status, evidence, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(target, category, subject) DO UPDATE SET
                value = excluded.value,
                status = excluded.status,
                evidence = COALESCE(excluded.evidence, facts.evidence),
                updated_at = excluded.updated_at
            """,
            (fact_id, norm_target, category, norm_subject, norm_value, status, norm_evidence, now),
        )
        row = conn.execute(
            "SELECT * FROM facts WHERE target = ? AND category = ? AND subject = ?",
            (norm_target, category, norm_subject),
        ).fetchone()
        return {"success": True, "fact": dict(row) if row else None}


@function_tool
def query_target_knowledge(
    ctx: RunContextWrapper,
    target: str,
    category: KnowledgeCategory | None = None,
    status: KnowledgeStatus | None = None,
    query: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Query persisted knowledge for a target from current and prior scans.

    Args:
        target: Target host, domain, or identifier (e.g. "example.com").
        category: Optional category filter (``endpoint``, ``technology``, etc.).
        status: Optional status filter (``observed``, ``open``, ``verified``, ``ruled_out``).
        query: Optional case-insensitive substring filter over subject and value.
        limit: Maximum number of facts to return (1-200, default 50).
    """
    if error := scope_error(ctx, target):
        return {"success": False, "error": error}
    db_path = db_path_for(target)
    if not db_path.exists():
        return {"success": True, "target": normalize_target_key(target), "count": 0, "facts": []}

    norm_target = normalize_target_key(target)
    bounded_limit = max(1, min(limit, 200))
    cat = clean_optional(category)
    st = clean_optional(status)
    q = clean_optional(query)
    like = f"%{q.lower()}%" if q else None

    with _LOCK, connect_db(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM facts
            WHERE target = ?
              AND (? IS NULL OR category = ?)
              AND (? IS NULL OR status = ?)
              AND (? IS NULL OR LOWER(subject) LIKE ? OR LOWER(value) LIKE ?)
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (norm_target, cat, cat, st, st, like, like, like, bounded_limit),
        ).fetchall()
        facts = [dict(r) for r in rows]
        return {
            "success": True,
            "target": norm_target,
            "count": len(facts),
            "facts": facts,
        }


@function_tool
def delete_target_fact(
    ctx: RunContextWrapper,
    target: str,
    fact_id: str,
) -> dict[str, Any]:
    """Delete a persisted fact from a target's knowledge store by its ``fact_...`` ID.

    Args:
        target: Target host, domain, or identifier (e.g. "example.com").
        fact_id: The ``fact_...`` ID returned by ``record_target_fact`` or
            ``query_target_knowledge``.
    """
    if error := scope_error(ctx, target):
        return {"success": False, "error": error}
    db_path = db_path_for(target)
    if not db_path.exists():
        return {"success": False, "fact_id": fact_id}

    with _LOCK, connect_db(db_path) as conn:
        cur = conn.execute("DELETE FROM facts WHERE id = ?", (fact_id.strip(),))
        return {"success": cur.rowcount > 0, "fact_id": fact_id}


@function_tool
def link_target_facts(
    ctx: RunContextWrapper,
    target: str,
    source_id: str,
    relation: str,
    target_id: str,
    evidence: str | None = None,
) -> dict[str, Any]:
    """Link two facts in the target's dual-graph (e.g. ``requires``, ``protected_by``, ``enables``).

    Args:
        target: Target host, domain, or identifier (e.g. "example.com").
        source_id: Source ``fact_...`` ID.
        relation: Relationship label (e.g. ``requires``, ``protected_by``, ``enables``).
        target_id: Target ``fact_...`` ID.
        evidence: Optional short reference supporting the edge.
    """
    if error := scope_error(ctx, target):
        return {"success": False, "error": error}
    norm_target = normalize_target_key(target)
    norm_rel = _truncate(relation.strip().lower().replace(" ", "_"), 64)
    if not norm_rel:
        return {"success": False, "error": "relation must not be empty"}
    edge_id = f"edge_{secrets.token_hex(6)}"
    now = datetime.now(UTC).isoformat()
    norm_evidence = _truncate(clean_optional(evidence) or "", 500) or None

    with _LOCK, connect_db(db_path_for(target)) as conn:
        conn.execute(
            """
            INSERT INTO edges (id, target, source_id, relation, target_id, evidence, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(target, source_id, relation, target_id) DO UPDATE SET
                evidence = COALESCE(excluded.evidence, edges.evidence),
                updated_at = excluded.updated_at
            """,
            (
                edge_id,
                norm_target,
                source_id.strip(),
                norm_rel,
                target_id.strip(),
                norm_evidence,
                now,
            ),
        )
        row = conn.execute(
            """
            SELECT * FROM edges
            WHERE target = ? AND source_id = ? AND relation = ? AND target_id = ?
            """,
            (norm_target, source_id.strip(), norm_rel, target_id.strip()),
        ).fetchone()
        return {"success": True, "edge": dict(row) if row else None}


@function_tool
def record_attack_chain(
    ctx: RunContextWrapper,
    target: str,
    title: str,
    steps: list[str],
    status: KnowledgeStatus = "open",
    confidence: ChainConfidence = "medium",
    evidence: str | None = None,
) -> dict[str, Any]:
    """Record or update a durable multi-step attack chain in the target's graph.

    Args:
        target: Target host, domain, or identifier (e.g. "example.com").
        title: Short unique title for the attack chain.
        steps: Ordered list of steps describing how findings/surfaces chain together.
        status: One of ``observed``, ``open``, ``verified``, or ``ruled_out``.
        confidence: One of ``low``, ``medium``, or ``high``.
        evidence: Optional short reference supporting the chain.
    """
    if error := scope_error(ctx, target):
        return {"success": False, "error": error}
    if status not in _VALID_STATUSES:
        return {"success": False, "error": f"Invalid status: {status!r}"}
    if confidence not in _VALID_CONFIDENCE:
        return {"success": False, "error": f"Invalid confidence: {confidence!r}"}

    norm_target = normalize_target_key(target)
    norm_title = _truncate(title.strip(), 256)
    cleaned_steps = [_truncate(str(s).strip(), 500) for s in steps[:20] if str(s).strip()]
    chain_id = f"chain_{secrets.token_hex(6)}"
    now = datetime.now(UTC).isoformat()
    norm_evidence = _truncate(clean_optional(evidence) or "", 1000) or None

    with _LOCK, connect_db(db_path_for(target)) as conn:
        conn.execute(
            """
            INSERT INTO attack_chains (
                id, target, title, steps_json, status, confidence, evidence, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(target, title) DO UPDATE SET
                steps_json = excluded.steps_json,
                status = excluded.status,
                confidence = excluded.confidence,
                evidence = COALESCE(excluded.evidence, attack_chains.evidence),
                updated_at = excluded.updated_at
            """,
            (
                chain_id,
                norm_target,
                norm_title,
                json.dumps(cleaned_steps),
                status,
                confidence,
                norm_evidence,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM attack_chains WHERE target = ? AND title = ?",
            (norm_target, norm_title),
        ).fetchone()
        if not row:
            return {"success": False, "error": "Failed to persist attack chain"}
        data = dict(row)
        data["steps"] = json.loads(data.pop("steps_json"))
        return {"success": True, "chain": data}


@function_tool
def get_target_graph(
    ctx: RunContextWrapper,
    target: str,
    limit: int = 25,
    query: str = "",
) -> dict[str, Any]:
    """Return the consolidated dual-graph (facts, edges, and attack chains) for planning.

    Args:
        target: Target host, domain, or identifier (e.g. "example.com").
        limit: Maximum number of records per section (1-200, default 25).
        query: Optional substring filter to retrieve only matching facts and chains.
    """
    if error := scope_error(ctx, target):
        return {"success": False, "error": error}
    db_path = db_path_for(target)
    norm_target = normalize_target_key(target)
    if not db_path.exists():
        return {
            "success": True,
            "target": norm_target,
            "facts": [],
            "edges": [],
            "attack_chains": [],
        }

    bounded = max(1, min(limit, 200))
    q = (query or "").strip().lower()
    with _LOCK, connect_db(db_path) as conn:
        if q:
            like = f"%{q}%"
            facts = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM facts WHERE target = ? "
                    "AND (LOWER(subject) LIKE ? OR LOWER(value) LIKE ? OR LOWER(category) LIKE ?) "
                    "ORDER BY updated_at DESC LIMIT ?",
                    (norm_target, like, like, like, bounded),
                ).fetchall()
            ]
        else:
            facts = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM facts WHERE target = ? ORDER BY updated_at DESC LIMIT ?",
                    (norm_target, bounded),
                ).fetchall()
            ]
        edges = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM edges WHERE target = ? ORDER BY updated_at DESC LIMIT ?",
                (norm_target, bounded),
            ).fetchall()
        ]
        chains: list[dict[str, Any]] = []
        for r in conn.execute(
            "SELECT * FROM attack_chains WHERE target = ? ORDER BY updated_at DESC LIMIT ?",
            (norm_target, bounded),
        ).fetchall():
            item = dict(r)
            item["steps"] = json.loads(item.pop("steps_json"))
            if q and q not in str(item.get("title", "")).lower():
                continue
            chains.append(item)

        return {
            "success": True,
            "target": norm_target,
            "facts": facts,
            "edges": edges,
            "attack_chains": chains,
        }
