"""Persistent subdomain tracker (SQLite + markdown file) surviving compaction & runs."""

from __future__ import annotations

import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from agents import RunContextWrapper, function_tool

from strix.llm import memory
from strix.tools.knowledge.store import (
    _knowledge_dir,
    connect_db,
    db_path_for,
    normalize_target_key,
)
from strix.tools.nullish import clean_optional
from strix.tools.scope import scope_error


ENV_TRACKER_DIR = "STRIX_TRACKER_DIR"

SubdomainStatus = Literal["unexplored", "in_progress", "tested", "blocked"]
_VALID_SUB_STATUSES = frozenset({"unexplored", "in_progress", "tested", "blocked"})
_SUB_LOCK = threading.RLock()


def _ensure_subdomains_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS subdomains (
            target TEXT NOT NULL,
            subdomain TEXT NOT NULL,
            status TEXT NOT NULL,
            tech TEXT,
            cdn_waf TEXT,
            notes TEXT,
            source TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (target, subdomain)
        )
        """
    )


def tracker_file_path(target: str) -> Path:
    """Return the human/agent-readable markdown tracker path for ``target``."""
    override = os.environ.get(ENV_TRACKER_DIR, "").strip()
    base = Path(override).expanduser() if override else _knowledge_dir()
    return base / f"{normalize_target_key(target)}_subdomains.md"


def _write_tracker_markdown(conn: Any, norm_target: str, target_raw: str) -> Path:
    rows = conn.execute(
        """
        SELECT subdomain, status, tech, cdn_waf, notes, updated_at
        FROM subdomains
        WHERE target = ?
        ORDER BY
            CASE status
                WHEN 'unexplored' THEN 0
                WHEN 'in_progress' THEN 1
                WHEN 'blocked' THEN 2
                ELSE 3
            END,
            subdomain ASC
        """,
        (norm_target,),
    ).fetchall()
    lines = [
        f"# Subdomain Tracker: {norm_target}",
        "",
        "| Subdomain | Status | Tech | CDN/WAF | Notes |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        sub = str(r["subdomain"]).replace("|", "/")
        st = str(r["status"])
        tech = str(r["tech"] or "-").replace("|", "/")
        cdn = str(r["cdn_waf"] or "-").replace("|", "/")
        notes = str(r["notes"] or "-").replace("|", "/")[:120]
        lines.append(f"| {sub} | {st} | {tech} | {cdn} | {notes} |")

    path = tracker_file_path(target_raw)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _pin_subdomain_summary(ctx: RunContextWrapper, target: str, conn: Any) -> None:
    inner = ctx.context if isinstance(ctx.context, dict) else {}
    agent_id = inner.get("agent_id")
    if not isinstance(agent_id, str) or not agent_id:
        return
    norm_target = normalize_target_key(target)
    rows = conn.execute(
        "SELECT subdomain, status FROM subdomains WHERE target = ? ORDER BY subdomain ASC",
        (norm_target,),
    ).fetchall()
    if not rows:
        return
    unexplored = [r["subdomain"] for r in rows if r["status"] in {"unexplored", "in_progress"}]
    tested = [r["subdomain"] for r in rows if r["status"] == "tested"]
    summary = (
        f"Subdomain tracker ({norm_target}): "
        f"{len(unexplored)} remaining [{', '.join(unexplored[:12])}], "
        f"{len(tested)} tested [{', '.join(tested[:8])}]. "
        "Call get_subdomain_tracker to see all."
    )
    memory.pin(agent_id, summary)


@function_tool
def track_subdomains(
    ctx: RunContextWrapper,
    target: str,
    subdomains: list[str],
    source: str | None = None,
) -> dict[str, Any]:
    """Persist all discovered subdomains into the target's tracker file and DB.

    New subdomains are recorded as ``unexplored``; existing ``in_progress`` or
    ``tested`` entries keep their progress. Also pins a summary into compaction
    memory so subdomains are never forgotten after context compaction.

    Args:
        target: Root target domain (e.g. "example.com").
        subdomains: List of discovered hostnames/subdomains.
        source: Optional discovery tool name (e.g. "subfinder+gau+alterx+dnsx").
    """
    if error := scope_error(ctx, target):
        return {"success": False, "error": error}
    norm_target = normalize_target_key(target)
    now = datetime.now(UTC).isoformat()
    src = clean_optional(source)
    cleaned = sorted({s.strip().lower().rstrip(".") for s in subdomains if s and s.strip()})
    if not cleaned:
        return {"success": False, "error": "subdomains list must not be empty"}

    added = 0
    with _SUB_LOCK, connect_db(db_path_for(target)) as conn:
        _ensure_subdomains_table(conn)
        for sub in cleaned:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO subdomains (
                    target, subdomain, status, source, updated_at
                )
                VALUES (?, ?, 'unexplored', ?, ?)
                """,
                (norm_target, sub[:256], src, now),
            )
            if cur.rowcount > 0:
                added += 1
        md_path = _write_tracker_markdown(conn, norm_target, target)
        _pin_subdomain_summary(ctx, target, conn)
        total = conn.execute(
            "SELECT COUNT(*) FROM subdomains WHERE target = ?", (norm_target,)
        ).fetchone()[0]

    return {
        "success": True,
        "target": norm_target,
        "added": added,
        "total": total,
        "tracker_file": str(md_path),
    }


@function_tool
def update_subdomain_status(
    ctx: RunContextWrapper,
    target: str,
    subdomain: str,
    status: SubdomainStatus,
    tech: str | None = None,
    cdn_waf: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Update a subdomain's testing status (unexplored/in_progress/tested/blocked).

    Args:
        target: Root target domain (e.g. "example.com").
        subdomain: Subdomain hostname (e.g. "legacy.example.com").
        status: One of ``unexplored``, ``in_progress``, ``tested``, or ``blocked``.
        tech: Optional detected tech stack / framework / server.
        cdn_waf: Optional CDN/WAF status (e.g. "none/origin" or "cloudflare").
        notes: Optional testing summary or key findings.
    """
    if error := scope_error(ctx, target):
        return {"success": False, "error": error}
    if status not in _VALID_SUB_STATUSES:
        return {"success": False, "error": f"Invalid status: {status!r}"}

    norm_target = normalize_target_key(target)
    norm_sub = subdomain.strip().lower().rstrip(".")[:256]
    now = datetime.now(UTC).isoformat()

    with _SUB_LOCK, connect_db(db_path_for(target)) as conn:
        _ensure_subdomains_table(conn)
        conn.execute(
            """
            INSERT INTO subdomains (target, subdomain, status, tech, cdn_waf, notes, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(target, subdomain) DO UPDATE SET
                status = excluded.status,
                tech = COALESCE(excluded.tech, subdomains.tech),
                cdn_waf = COALESCE(excluded.cdn_waf, subdomains.cdn_waf),
                notes = COALESCE(excluded.notes, subdomains.notes),
                updated_at = excluded.updated_at
            """,
            (
                norm_target,
                norm_sub,
                status,
                clean_optional(tech),
                clean_optional(cdn_waf),
                clean_optional(notes),
                now,
            ),
        )
        md_path = _write_tracker_markdown(conn, norm_target, target)
        _pin_subdomain_summary(ctx, target, conn)
        row = conn.execute(
            "SELECT * FROM subdomains WHERE target = ? AND subdomain = ?",
            (norm_target, norm_sub),
        ).fetchone()

    return {
        "success": True,
        "subdomain": dict(row) if row else None,
        "tracker_file": str(md_path),
    }


@function_tool
def get_subdomain_tracker(
    ctx: RunContextWrapper,
    target: str,
    status: SubdomainStatus | None = None,
) -> dict[str, Any]:
    """Read the persistent subdomain tracker for ``target`` (survives context compaction).

    Args:
        target: Root target domain (e.g. "example.com").
        status: Optional filter: ``unexplored``, ``in_progress``, ``tested``, or ``blocked``.
    """
    if error := scope_error(ctx, target):
        return {"success": False, "error": error}
    db_path = db_path_for(target)
    norm_target = normalize_target_key(target)
    if not db_path.exists():
        return {"success": True, "target": norm_target, "counts": {}, "subdomains": []}

    st = clean_optional(status)
    with _SUB_LOCK, connect_db(db_path) as conn:
        _ensure_subdomains_table(conn)
        rows = conn.execute(
            """
            SELECT * FROM subdomains
            WHERE target = ? AND (? IS NULL OR status = ?)
            ORDER BY subdomain ASC
            """,
            (norm_target, st, st),
        ).fetchall()
        all_rows = conn.execute(
            "SELECT status, COUNT(*) AS cnt FROM subdomains WHERE target = ? GROUP BY status",
            (norm_target,),
        ).fetchall()
        counts = {r["status"]: r["cnt"] for r in all_rows}

    return {
        "success": True,
        "target": norm_target,
        "counts": counts,
        "tracker_file": str(tracker_file_path(target)),
        "subdomains": [dict(r) for r in rows],
    }


def _active_scan_target_keys() -> list[str]:
    """Return normalized DB keys for the currently running scan's targets, if any."""
    try:
        from strix.report.state import get_global_report_state  # noqa: PLC0415

        targets_info = get_global_report_state().run_record.get("targets_info") or []
    except Exception:  # noqa: BLE001
        return []
    keys: list[str] = []
    seen: set[str] = set()
    for entry in targets_info:
        if not isinstance(entry, dict):
            continue
        details = entry.get("details") if isinstance(entry.get("details"), dict) else {}
        candidates = (
            entry.get("original"),
            details.get("target_url"),
            details.get("target_path"),
            details.get("target_repo"),
        )
        for raw in candidates:
            if isinstance(raw, str) and raw.strip():
                key = normalize_target_key(raw)
                if key not in seen:
                    seen.add(key)
                    keys.append(key)
    return keys


def checkpoint_knowledge_facts(
    max_entries: int = 8,
    targets: list[str] | tuple[str, ...] | None = None,
) -> list[str]:
    """Return compact pinned summary lines for the active scan's target DBs."""
    kdir = _knowledge_dir()
    if not kdir.is_dir():
        return []
    if targets is not None:
        keys = list(dict.fromkeys(normalize_target_key(t) for t in targets if t and t.strip()))
        db_files = [kdir / f"{key}.db" for key in keys if (kdir / f"{key}.db").is_file()][
            :max_entries
        ]
    else:
        active_keys = _active_scan_target_keys()
        if active_keys:
            db_files = [
                kdir / f"{key}.db" for key in active_keys if (kdir / f"{key}.db").is_file()
            ][:max_entries]
        else:
            db_files = sorted(kdir.glob("*.db"))[:max_entries]

    facts: list[str] = []
    for db_file in db_files:
        try:
            with _SUB_LOCK, connect_db(db_file) as conn:
                _ensure_subdomains_table(conn)
                rows = conn.execute(
                    "SELECT target, subdomain, status FROM subdomains ORDER BY updated_at DESC"
                ).fetchall()
                if rows:
                    target_name = str(rows[0]["target"])
                    rem = [
                        str(r["subdomain"])
                        for r in rows
                        if r["status"] in {"unexplored", "in_progress"}
                    ]
                    done = [str(r["subdomain"]) for r in rows if r["status"] == "tested"]
                    facts.append(
                        f"Subdomains ({target_name}): {len(rem)} remaining "
                        f"[{', '.join(rem[:10])}], {len(done)} tested [{', '.join(done[:6])}]"
                    )
                chains = conn.execute(
                    "SELECT target, title FROM attack_chains WHERE status = 'open' LIMIT 5"
                ).fetchall()
                if chains:
                    facts.append(
                        f"Open chains ({chains[0]['target']}): "
                        f"{', '.join(str(c['title']) for c in chains)}"
                    )
        except Exception:  # noqa: BLE001, S112
            continue
    return facts
