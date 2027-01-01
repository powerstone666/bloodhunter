"""Structured store for non-reportable security primitives & chain candidates.

Hardened targets rarely expose a single standalone critical bug — real findings
come from chaining 2-3 lower-impact primitives (e.g., an open redirect + an
OAuth quirk, a self-XSS + CSRF, or a cache quirk + reflected input). This module
persists those primitives in the per-target SQLite knowledge DB so they are not
discarded by the zero-impact report gate and can be synthesized into chains.
"""

from __future__ import annotations

import secrets
import threading
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from agents import RunContextWrapper, function_tool

from strix.tools.knowledge.store import connect_db, db_path_for, normalize_target_key
from strix.tools.nullish import clean_optional


if TYPE_CHECKING:
    import sqlite3


_PRIM_LOCK = threading.RLock()

_VALID_STATUSES = frozenset({"open", "chained", "dismissed"})

# Tuples of (category_a, category_b, chain_idea).
_CHAIN_RECIPES: tuple[tuple[str, str, str], ...] = (
    (
        "open_redirect",
        "oauth_quirk",
        "Chain open redirect with OAuth redirect_uri to steal auth codes or tokens.",
    ),
    ("self_xss", "csrf", "Chain CSRF with self-XSS to execute script in a victim's session."),
    (
        "cache_quirk",
        "reflected_input",
        "Chain cache poisoning quirk with reflected input for stored XSS or response hijacking.",
    ),
    (
        "cors_quirk",
        "sensitive_read",
        "Chain permissive CORS with an authenticated read endpoint to exfiltrate user data.",
    ),
    (
        "postmessage",
        "open_redirect",
        "Chain permissive postMessage handler with open redirect or XSS for DOM takeover.",
    ),
    (
        "html_injection",
        "pdf_or_email",
        (
            "Check whether HTML injection inside PDF/email rendering reaches "
            "internal URLs or local files."
        ),
    ),
    (
        "ssrf_egress",
        "internal_service",
        "Chain verified SSRF egress with an observed internal service/metadata endpoint read-only.",
    ),
    (
        "password_reset_quirk",
        "open_redirect",
        "Chain host/redirect quirk on password reset to leak reset tokens via Referer.",
    ),
    (
        "xss",
        "csrf",
        "Chain XSS with state-changing CSRF-protected endpoints for full account/admin takeover.",
    ),
    (
        "idor_partial",
        "state_transition",
        (
            "Chain partial object-level access with out-of-order state transition "
            "for privilege escalation."
        ),
    ),
    (
        "subdomain_takeover",
        "wildcard_cookie",
        (
            "Chain dangling subdomain takeover with Domain=.target.com cookie scope "
            "for session hijacking / ATO."
        ),
    ),
    (
        "graphql_node_id",
        "nested_idor",
        (
            "Test whether GraphQL global Node IDs or nested object IDs bypass "
            "parent-level ownership checks."
        ),
    ),
)


def _ensure_primitives_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS primitives (
            id TEXT PRIMARY KEY,
            target TEXT NOT NULL,
            host TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL,
            summary TEXT NOT NULL,
            endpoint TEXT NOT NULL DEFAULT '',
            evidence TEXT NOT NULL DEFAULT '',
            pair_hint TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            updated_at TEXT NOT NULL,
            UNIQUE(target, host, category, summary)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_primitives_target ON primitives(target, status)")


def save_primitive(
    target: str,
    category: str,
    summary: str,
    *,
    host: str = "",
    endpoint: str = "",
    evidence: str = "",
    pair_hint: str = "",
    status: str = "open",
) -> dict[str, Any]:
    """Upsert one non-reportable primitive into the per-target SQLite store."""
    norm_target = normalize_target_key(target)
    norm_cat = (category or "").strip().lower().replace(" ", "_")[:80]
    norm_summary = (summary or "").strip()[:500]
    if not norm_cat or not norm_summary:
        return {"success": False, "error": "category and summary are required"}
    norm_status = (status or "open").strip().lower()
    if norm_status not in _VALID_STATUSES:
        return {
            "success": False,
            "error": f"Invalid status: {status!r}. Use {sorted(_VALID_STATUSES)}",
        }

    norm_host = (clean_optional(host) or "").strip().lower()[:255]
    norm_endpoint = (clean_optional(endpoint) or "").strip()[:500]
    norm_evidence = (clean_optional(evidence) or "").strip()[:1000]
    norm_pair = (clean_optional(pair_hint) or "").strip()[:300]
    now = datetime.now(UTC).isoformat()
    prim_id = f"prim_{secrets.token_hex(6)}"

    with _PRIM_LOCK, connect_db(db_path_for(target)) as conn:
        _ensure_primitives_table(conn)
        conn.execute(
            """
            INSERT INTO primitives (
                id, target, host, category, summary, endpoint,
                evidence, pair_hint, status, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(target, host, category, summary) DO UPDATE SET
                endpoint = COALESCE(NULLIF(excluded.endpoint, ''), primitives.endpoint),
                evidence = COALESCE(NULLIF(excluded.evidence, ''), primitives.evidence),
                pair_hint = COALESCE(NULLIF(excluded.pair_hint, ''), primitives.pair_hint),
                status = excluded.status,
                updated_at = excluded.updated_at
            """,
            (
                prim_id,
                norm_target,
                norm_host,
                norm_cat,
                norm_summary,
                norm_endpoint,
                norm_evidence,
                norm_pair,
                norm_status,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM primitives WHERE target = ? AND host = ? "
            "AND category = ? AND summary = ?",
            (norm_target, norm_host, norm_cat, norm_summary),
        ).fetchone()
        return {"success": True, "primitive": dict(row) if row else None}


def _find_chain_candidates(primitives: list[dict[str, Any]]) -> list[dict[str, Any]]:
    open_items = [p for p in primitives if p.get("status") == "open"]
    by_cat: dict[str, list[dict[str, Any]]] = {}
    for item in open_items:
        by_cat.setdefault(str(item.get("category") or ""), []).append(item)

    candidates: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for cat_a, cat_b, idea in _CHAIN_RECIPES:
        items_a = by_cat.get(cat_a) or []
        items_b = by_cat.get(cat_b) or []
        if not items_a or not items_b:
            continue
        for a in items_a[:3]:
            for b in items_b[:3]:
                if a["id"] == b["id"]:
                    continue
                pair_key = (min(a["id"], b["id"]), max(a["id"], b["id"]))
                if pair_key in seen:
                    continue
                seen.add(pair_key)
                same_host = bool(a.get("host")) and a.get("host") == b.get("host")
                candidates.append(
                    {
                        "pair": [a["id"], b["id"]],
                        "categories": [cat_a, cat_b],
                        "same_host": same_host,
                        "idea": idea,
                        "summaries": [a["summary"], b["summary"]],
                    }
                )
    candidates.sort(key=lambda c: not c["same_host"])
    return candidates[:15]


def fetch_primitives(
    target: str,
    *,
    category: str = "",
    status: str = "open",
    limit: int = 30,
) -> dict[str, Any]:
    """Read stored primitives and deterministic chain candidates for a target."""
    db_path = db_path_for(target)
    norm_target = normalize_target_key(target)
    if not db_path.exists():
        return {
            "success": True,
            "target": norm_target,
            "count": 0,
            "primitives": [],
            "chain_candidates": [],
        }

    norm_cat = (clean_optional(category) or "").strip().lower().replace(" ", "_")
    norm_status = (clean_optional(status) or "").strip().lower()
    bounded = max(1, min(int(limit or 30), 200))

    clauses = ["target = ?"]
    params: list[Any] = [norm_target]
    if norm_cat:
        clauses.append("category = ?")
        params.append(norm_cat)
    if norm_status and norm_status != "all":
        clauses.append("status = ?")
        params.append(norm_status)

    with _PRIM_LOCK, connect_db(db_path) as conn:
        _ensure_primitives_table(conn)
        # Clauses are fixed literals built above; all values are parameterized.
        query = (
            f"SELECT * FROM primitives WHERE {' AND '.join(clauses)} "  # noqa: S608
            "ORDER BY updated_at DESC LIMIT ?"
        )
        rows = conn.execute(query, (*params, bounded)).fetchall()
        items = [dict(r) for r in rows]
        all_open_rows = conn.execute(
            "SELECT * FROM primitives WHERE target = ? AND status = 'open' "
            "ORDER BY updated_at DESC LIMIT 100",
            (norm_target,),
        ).fetchall()
        chain_candidates = _find_chain_candidates([dict(r) for r in all_open_rows])
        return {
            "success": True,
            "target": norm_target,
            "count": len(items),
            "primitives": items,
            "chain_candidates": chain_candidates,
        }


@function_tool
def record_primitive(
    ctx: RunContextWrapper,
    target: str,
    category: str,
    summary: str,
    host: str = "",
    endpoint: str = "",
    evidence: str = "",
    pair_hint: str = "",
    status: str = "open",
) -> dict[str, Any]:
    """Save a non-reportable low-impact security primitive for later chaining.

    Use this instead of discarding quirks that aren't standalone High/Critical
    findings (e.g. ``open_redirect``, ``oauth_quirk``, ``self_xss``, ``csrf``,
    ``cache_quirk``, ``cors_quirk``, ``postmessage``, ``html_injection``,
    ``pdf_or_email``, ``ssrf_egress``, ``state_transition``).
    """
    _ = ctx
    return save_primitive(
        target,
        category,
        summary,
        host=host,
        endpoint=endpoint,
        evidence=evidence,
        pair_hint=pair_hint,
        status=status,
    )


@function_tool
def list_primitives(
    ctx: RunContextWrapper,
    target: str,
    category: str = "",
    status: str = "open",
    limit: int = 30,
) -> dict[str, Any]:
    """List saved security primitives and suggested chain candidates for a target."""
    _ = ctx
    return fetch_primitives(target, category=category, status=status, limit=limit)
