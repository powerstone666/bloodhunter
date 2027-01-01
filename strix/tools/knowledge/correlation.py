"""Cross-app / cross-subdomain relationship & trust-boundary correlation map.

Connects separate subdomains and apps discovered during recon like an
investigator's link board: identifies shared backends, IPs, JWT/auth issuers,
cookie domains, user/role stores, cloud buckets, and third-party keys, and
surfaces **weak-link pivot paths** (weak/unprotected app -> hardened main app).
"""

from __future__ import annotations

import json
import re
import secrets
import threading
from collections import defaultdict
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from agents import RunContextWrapper, function_tool

from strix.tools.knowledge.store import connect_db, db_path_for, normalize_target_key
from strix.tools.nullish import clean_optional
from strix.tools.scope import scope_error


if TYPE_CHECKING:
    import sqlite3


_CORR_LOCK = threading.RLock()

_WEAK_HOST_HINTS = (
    "old",
    "legacy",
    "dev",
    "stage",
    "staging",
    "test",
    "qa",
    "uat",
    "beta",
    "alpha",
    "v1",
    "internal",
    "admin",
    "partner",
    "vendor",
    "sandbox",
    "demo",
)

_HIGH_VALUE_RELATIONS = frozenset(
    {
        "shared_backend",
        "shared_api",
        "shared_ip",
        "shared_auth_issuer",
        "shared_cookie_domain",
        "shared_oauth",
        "shared_token",
        "shared_user_store",
        "shared_role_model",
        "shared_storage",
        "shared_db",
        "shared_third_party_key",
        "trusts_origin",
        "weak_link_to",
    }
)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _ensure_relations_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS app_relations (
            id TEXT PRIMARY KEY,
            target TEXT NOT NULL,
            source_app TEXT NOT NULL,
            target_app TEXT NOT NULL,
            relation TEXT NOT NULL,
            shared_value TEXT,
            confidence TEXT NOT NULL DEFAULT 'medium',
            evidence TEXT,
            updated_at TEXT NOT NULL,
            UNIQUE(target, source_app, target_app, relation, shared_value)
        )
        """
    )


def _clean_host(raw: str) -> str:
    val = (raw or "").strip().lower()
    if "://" in val:
        val = val.split("://", 1)[1]
    return val.split("/", 1)[0].split("?", 1)[0].strip()


def _host_weakness_score(host: str, *, cdn_waf: str = "", tech: str = "", notes: str = "") -> int:
    """Heuristic score: higher = likely weaker / softer entry point."""
    score = 0
    low_host = host.lower()
    low_waf = (cdn_waf or "").lower()
    low_tech = (tech or "").lower()
    low_notes = (notes or "").lower()
    labels = re.split(r"[.-]", low_host)
    if any(hint in labels for hint in _WEAK_HOST_HINTS):
        score += 3
    if not low_waf or low_waf in {"none", "no", "direct", "origin"}:
        score += 2
    if any(t in low_tech for t in ("php", "wordpress", "drupal", "joomla", "tomcat", "jenkins")):
        score += 1
    if any(
        k in low_notes
        for k in ("open signup", "no waf", "legacy", "old", "debug", "role", "unauth")
    ):
        score += 2
    if any(
        w in low_waf for w in ("cloudflare", "akamai", "fastly", "cloudfront", "imperva", "waf")
    ):
        score -= 2
    return score


def _infer_ties_from_facts(conn: sqlite3.Connection, norm_target: str) -> list[dict[str, Any]]:
    """Infer cross-subdomain ties from stored ``facts`` sharing identical values."""
    rows = conn.execute(
        "SELECT category, subject, value, evidence FROM facts WHERE target = ?",
        (norm_target,),
    ).fetchall()

    # Map normalized shared-attribute value -> list of hosts mentioning it.
    value_to_hosts: dict[tuple[str, str], set[str]] = defaultdict(set)
    host_re = re.compile(r"\b([a-z0-9-]+(?:\.[a-z0-9-]+)+)\b", re.IGNORECASE)
    interesting_cats = {"technology", "auth_role", "asset", "control", "endpoint"}

    for r in rows:
        cat = str(r["category"] or "").lower()
        if cat not in interesting_cats:
            continue
        subj = str(r["subject"] or "")
        val = str(r["value"] or "").strip()
        ev = str(r["evidence"] or "")
        blob = f"{subj} {val} {ev}"
        hosts = {
            h.lower()
            for h in host_re.findall(blob)
            if "." in h and not h.lower().endswith((".js", ".css", ".png", ".jpg", ".json", ".md"))
        }
        if len(hosts) >= 2:
            key = (cat, val[:120] if val else subj[:120])
            value_to_hosts[key].update(hosts)

    inferred: list[dict[str, Any]] = []
    for (cat, shared_val), hosts in value_to_hosts.items():
        ordered = sorted(hosts)
        if len(ordered) < 2 or len(ordered) > 12:
            continue
        rel = (
            "shared_auth_issuer"
            if cat == "auth_role"
            else "shared_backend"
            if cat in {"endpoint", "asset"}
            else "shared_infra"
        )
        for i, src in enumerate(ordered):
            inferred.extend(
                {
                    "source_app": src,
                    "target_app": dst,
                    "relation": rel,
                    "shared_value": shared_val,
                    "confidence": "inferred",
                    "evidence": f"Both referenced alongside {cat}:{shared_val}",
                }
                for dst in ordered[i + 1 :]
            )
    return inferred[:40]


def record_app_relation(
    *,
    target: str,
    source_app: str,
    target_app: str,
    relation: str,
    shared_value: str | None = None,
    confidence: str = "medium",
    evidence: str | None = None,
) -> dict[str, Any]:
    norm_target = normalize_target_key(target)
    src = _clean_host(source_app)
    dst = _clean_host(target_app)
    rel = (relation or "").strip().lower().replace(" ", "_")
    if not src or not dst or not rel:
        return {"success": False, "error": "source_app, target_app, and relation are required"}

    conf = (confidence or "medium").strip().lower()
    if conf not in {"low", "medium", "high"}:
        conf = "medium"
    sv = clean_optional(shared_value) or ""
    ev = clean_optional(evidence)

    db_path = db_path_for(target)
    with _CORR_LOCK, connect_db(db_path) as conn:
        _ensure_relations_table(conn)
        rid = f"rel_{secrets.token_hex(6)}"
        now = _now_iso()
        conn.execute(
            """
            INSERT INTO app_relations
                (
                    id, target, source_app, target_app, relation,
                    shared_value, confidence, evidence, updated_at
                )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(target, source_app, target_app, relation, shared_value)
            DO UPDATE SET
                confidence = excluded.confidence,
                evidence = COALESCE(excluded.evidence, app_relations.evidence),
                updated_at = excluded.updated_at
            """,
            (rid, norm_target, src, dst, rel, sv, conf, ev, now),
        )
        conn.commit()

    return {
        "success": True,
        "target": norm_target,
        "relation": {
            "source_app": src,
            "target_app": dst,
            "relation": rel,
            "shared_value": sv,
            "confidence": conf,
            "evidence": ev,
        },
        "high_value": rel in _HIGH_VALUE_RELATIONS,
    }


def build_app_relationship_map(target: str) -> dict[str, Any]:
    norm_target = normalize_target_key(target)
    db_path = db_path_for(target)
    if not db_path.is_file():
        return {
            "success": True,
            "target": norm_target,
            "relations": [],
            "weak_link_pivots": [],
            "summary_graph": "(no app relationships recorded yet)",
        }

    with _CORR_LOCK, connect_db(db_path) as conn:
        _ensure_relations_table(conn)
        explicit_rows = conn.execute(
            "SELECT source_app, target_app, relation, shared_value, confidence, evidence "
            "FROM app_relations WHERE target = ? ORDER BY updated_at DESC",
            (norm_target,),
        ).fetchall()

        sub_meta: dict[str, dict[str, str]] = {}
        try:
            sub_rows = conn.execute(
                "SELECT subdomain, cdn_waf, tech, notes FROM subdomains WHERE target = ?",
                (norm_target,),
            ).fetchall()
            for sr in sub_rows:
                host = _clean_host(str(sr["subdomain"] or ""))
                if host:
                    sub_meta[host] = {
                        "cdn_waf": str(sr["cdn_waf"] or ""),
                        "tech": str(sr["tech"] or ""),
                        "notes": str(sr["notes"] or ""),
                    }
        except Exception:  # noqa: BLE001 - subdomains table may not exist yet
            sub_meta = {}

        inferred = _infer_ties_from_facts(conn, norm_target)

    explicit = [dict(r) for r in explicit_rows]
    seen_edges = {
        (r["source_app"], r["target_app"], r["relation"], r.get("shared_value") or "")
        for r in explicit
    }
    all_relations = list(explicit)
    for item in inferred:
        edge_key = (
            item["source_app"],
            item["target_app"],
            item["relation"],
            item.get("shared_value") or "",
        )
        if edge_key not in seen_edges:
            seen_edges.add(edge_key)
            all_relations.append(item)

    # Rank weak-link pivot opportunities (softer host -> hardened/main host).
    pivots: list[dict[str, Any]] = []
    for rel in all_relations:
        a = str(rel["source_app"])
        b = str(rel["target_app"])
        score_a = _host_weakness_score(a, **sub_meta.get(a, {}))
        score_b = _host_weakness_score(b, **sub_meta.get(b, {}))
        if score_a == score_b and rel["relation"] != "weak_link_to":
            continue
        weak, strong = (a, b) if score_a >= score_b else (b, a)
        pivots.append(
            {
                "weak_entry": weak,
                "strong_target": strong,
                "relation": rel["relation"],
                "shared_value": rel.get("shared_value") or "",
                "weak_score": max(score_a, score_b),
                "strong_score": min(score_a, score_b),
                "advice": (
                    f"Prioritize weaker `{weak}` to test `{rel['relation']}` "
                    f"pivot/trust boundary into `{strong}` instead of hammering it directly."
                ),
            }
        )
    pivots.sort(key=lambda p: (p["weak_score"] - p["strong_score"], p["weak_score"]), reverse=True)

    lines = [
        f"{r['source_app']} --[{r['relation']}"
        + (f": {r['shared_value']}" if r.get("shared_value") else "")
        + f" ({r['confidence']})]--> {r['target_app']}"
        for r in all_relations[:25]
    ]
    return {
        "success": True,
        "target": norm_target,
        "relations": all_relations,
        "weak_link_pivots": pivots[:10],
        "summary_graph": "\n".join(lines) or "(no app relationships recorded yet)",
    }


@function_tool(timeout=15)
async def link_app_relation(
    ctx: RunContextWrapper,
    target: str,
    source_app: str,
    target_app: str,
    relation: str,
    shared_value: str | None = None,
    confidence: str = "medium",
    evidence: str | None = None,
) -> str:
    """Record a shared trust-boundary tie between two subdomains/apps.

    Use this like an investigator's link board whenever two apps share:
    ``shared_backend``, ``shared_api``, ``shared_ip``, ``shared_auth_issuer``,
    ``shared_cookie_domain``, ``shared_oauth``, ``shared_token``,
    ``shared_user_store``, ``shared_role_model``, ``shared_storage``,
    ``shared_db``, ``shared_third_party_key``, ``trusts_origin``, or ``weak_link_to``.

    Args:
        target: The root target/engagement this relation belongs to.
        source_app: The subdomain/app the tie is recorded from.
        target_app: The subdomain/app the tie points to.
        relation: The relation kind, e.g. ``shared_backend`` or ``trusts_origin``.
        shared_value: The concrete shared value (IP, issuer, cookie domain, …), if known.
        confidence: How sure you are of this tie: ``low``, ``medium``, or ``high``.
        evidence: A short note on how you discovered the tie.
    """
    if error := scope_error(ctx, target):
        return json.dumps({"success": False, "error": error})
    return json.dumps(
        record_app_relation(
            target=target,
            source_app=source_app,
            target_app=target_app,
            relation=relation,
            shared_value=shared_value,
            confidence=confidence,
            evidence=evidence,
        ),
        ensure_ascii=False,
    )


@function_tool(timeout=15)
async def get_app_relationship_map(ctx: RunContextWrapper, target: str) -> str:
    """Return the cross-app relationship graph and ranked weak-link pivot paths.

    Highlights where a softer/legacy/no-WAF subdomain shares a backend, auth
    issuer, user store, cookie domain, or cloud resource with a hardened main app.

    Args:
        target: The root target/engagement to build the relationship map for.
    """
    if error := scope_error(ctx, target):
        return json.dumps({"success": False, "error": error})
    return json.dumps(build_app_relationship_map(target), ensure_ascii=False)
