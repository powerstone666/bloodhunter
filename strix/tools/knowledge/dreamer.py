"""Background Dreamer consolidation pass for the per-target dual-graph."""

from __future__ import annotations

import json
import re
import secrets
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from agents import RunContextWrapper, function_tool

from strix.tools.knowledge.store import (
    _LOCK,
    connect_db,
    db_path_for,
    normalize_target_key,
)
from strix.tools.scope import scope_error


_UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
_NUMERIC_SEG_RE = re.compile(r"/\d+(?=/|$)")
_AI_KEYWORDS = (
    "llm",
    "chatbot",
    "rag",
    "mcp",
    "prompt",
    "ai_agent",
    "openai",
    "anthropic",
)
_LFI_KEYWORDS = ("lfi", "path traversal", "directory traversal", "local file")
_BRIDGE_KEYWORDS = ("upload", "xss", "open redirect", "jwt", "oauth", "ssti", "xxe")


def _parameterize_endpoint(subject: str) -> str:
    norm = _UUID_RE.sub("{uuid}", subject)
    return _NUMERIC_SEG_RE.sub("/{id}", norm)


def _synthesize_chain_candidates(
    facts: list[dict[str, Any]],
    existing_subjects: set[tuple[str, str]],
) -> list[tuple[str, list[str], str]]:
    """Derive multi-step attack-chain candidates from observed and verified facts."""
    verified_findings = [
        f for f in facts if f["category"] == "finding" and f["status"] == "verified"
    ]
    auth_roles = [f for f in facts if f["category"] == "auth_role"]
    internal_assets = [
        f
        for f in facts
        if f["category"] in {"asset", "endpoint"}
        and any(
            k in f["value"].lower() or k in f["subject"].lower()
            for k in ("internal", "metadata", "169.254", "admin")
        )
    ]
    param_endpoints = [
        sub
        for cat, sub in existing_subjects
        if cat == "endpoint" and ("{id}" in sub or "{uuid}" in sub)
    ]
    ai_surfaces = [
        f
        for f in facts
        if f["category"] in {"technology", "endpoint", "asset", "finding"}
        and any(k in f["subject"].lower() or k in f["value"].lower() for k in _AI_KEYWORDS)
    ]

    candidates: list[tuple[str, list[str], str]] = []
    for finding in verified_findings:
        text = f"{finding['subject']} {finding['value']}".lower()
        if "ssrf" in text and internal_assets:
            candidates.append(
                (
                    f"SSRF pivot to internal surface ({finding['subject']})",
                    [
                        f"Use verified SSRF at {finding['subject']}",
                        f"Probe internal target {internal_assets[0]['subject']}",
                    ],
                    finding["id"],
                )
            )
        if any(k in text for k in _LFI_KEYWORDS):
            candidates.append(
                (
                    f"LFI to secret/config or RCE ({finding['subject']})",
                    [
                        f"Read .env, config, and /proc/self/environ via {finding['subject']}",
                        "Check log/session-file poisoning or exposed keys to pivot to RCE",
                    ],
                    finding["id"],
                )
            )
        if any(k in text for k in ("secret", "token", "key", "credential")) and (
            auth_roles or internal_assets
        ):
            candidates.append(
                (
                    f"Credential/token reuse pivot ({finding['subject']})",
                    [
                        f"Extract leaked credential/token from {finding['subject']}",
                        "Replay against authenticated/privileged endpoints via identity_diff",
                    ],
                    finding["id"],
                )
            )
        if any(k in text for k in _BRIDGE_KEYWORDS) and (
            auth_roles or param_endpoints or internal_assets
        ):
            candidates.append(
                (
                    f"Capability bridge ({finding['subject']})",
                    [
                        f"Leverage verified capability in {finding['subject']}",
                        "Chain toward privileged endpoints, session takeover, or internal access",
                    ],
                    finding["id"],
                )
            )

    if ai_surfaces:
        target_ai = ai_surfaces[0]
        candidates.append(
            (
                f"AI/LLM surface to OOB/tool-abuse chain ({target_ai['subject']})",
                [
                    "Allocate OOB probe via allocate_oob_probe",
                    f"Test indirect prompt injection / tool abuse on {target_ai['subject']}",
                    "Verify outbound callback with poll_oob_interactions",
                ],
                target_ai["id"],
            )
        )

    if param_endpoints and len(auth_roles) >= 2:
        candidates.append(
            (
                "Multi-role IDOR/BOLA across parameterized endpoints",
                [
                    f"Select parameterized endpoints: {', '.join(sorted(param_endpoints)[:5])}",
                    "Run identity_diff across observed auth_roles and unauthenticated baseline",
                ],
                f"roles:{len(auth_roles)}",
            )
        )
    return candidates


def consolidate_target_graph(target: str) -> dict[str, Any]:
    """Run deterministic Dreamer consolidation on ``target``'s dual-graph.

    - Cleans up orphan edges.
    - Parameterizes repeated numeric/UUID endpoints into ``{id}`` / ``{uuid}`` patterns.
    - Synthesizes candidate multi-step ``attack_chains`` and planner directives.
    """
    db_path = db_path_for(target)
    norm_target = normalize_target_key(target)
    if not db_path.exists():
        return {
            "success": True,
            "target": norm_target,
            "orphans_removed": 0,
            "endpoints_normalized": 0,
            "chains_synthesized": 0,
            "open_chains": [],
            "can_finish": True,
            "directives": [],
        }

    now = datetime.now(UTC).isoformat()
    endpoints_normalized = 0
    chains_synthesized = 0

    with _LOCK, connect_db(db_path) as conn:
        cur = conn.execute(
            """
            DELETE FROM edges
            WHERE target = ?
              AND (
                source_id NOT IN (SELECT id FROM facts WHERE target = ?)
                OR target_id NOT IN (SELECT id FROM facts WHERE target = ?)
              )
            """,
            (norm_target, norm_target, norm_target),
        )
        orphans_removed = cur.rowcount

        facts = [
            dict(r)
            for r in conn.execute("SELECT * FROM facts WHERE target = ?", (norm_target,)).fetchall()
        ]

        by_template: dict[str, list[str]] = defaultdict(list)
        existing_subjects = {(f["category"], f["subject"]) for f in facts}
        for f in facts:
            if f["category"] == "endpoint":
                tmpl = _parameterize_endpoint(f["subject"])
                if tmpl != f["subject"]:
                    by_template[tmpl].append(f["subject"])

        for tmpl, samples in by_template.items():
            if len(samples) >= 2 and ("endpoint", tmpl) not in existing_subjects:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO facts (
                        id, target, category, subject, value, status, evidence, updated_at
                    )
                    VALUES (?, ?, 'endpoint', ?, ?, 'open', ?, ?)
                    """,
                    (
                        f"fact_{secrets.token_hex(6)}",
                        norm_target,
                        tmpl,
                        f"Parameterized endpoint consolidated from {len(samples)} samples",
                        ", ".join(sorted(samples)[:5]),
                        now,
                    ),
                )
                endpoints_normalized += 1
                existing_subjects.add(("endpoint", tmpl))

        for title, steps, evidence in _synthesize_chain_candidates(facts, existing_subjects):
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO attack_chains (
                    id, target, title, steps_json, status, confidence, evidence, updated_at
                )
                VALUES (?, ?, ?, ?, 'open', 'medium', ?, ?)
                """,
                (
                    f"chain_{secrets.token_hex(6)}",
                    norm_target,
                    title[:256],
                    json.dumps(steps),
                    evidence,
                    now,
                ),
            )
            if cur.rowcount > 0:
                chains_synthesized += 1

        open_chains = [
            dict(r)["title"]
            for r in conn.execute(
                "SELECT title FROM attack_chains WHERE target = ? AND status = 'open'",
                (norm_target,),
            ).fetchall()
        ]
        open_hypotheses = [
            f["subject"] for f in facts if f["category"] == "hypothesis" and f["status"] == "open"
        ]
        directives: list[dict[str, str]] = []
        if open_chains:
            preview = ", ".join(open_chains[:5])
            directives.append(
                {
                    "action": "pivot_surface",
                    "reason": f"{len(open_chains)} open attack chain(s) remain: {preview}",
                }
            )
        if open_hypotheses:
            directives.append(
                {
                    "action": "pivot_surface",
                    "reason": f"{len(open_hypotheses)} open hypothesis/hypotheses remain untested",
                }
            )

    return {
        "success": True,
        "target": norm_target,
        "orphans_removed": orphans_removed,
        "endpoints_normalized": endpoints_normalized,
        "chains_synthesized": chains_synthesized,
        "open_chains": open_chains,
        "can_finish": not bool(open_chains or open_hypotheses),
        "directives": directives,
    }


@function_tool
def run_dreamer_consolidation(ctx: RunContextWrapper, target: str) -> dict[str, Any]:
    """Run Dreamer consolidation on ``target``'s dual-graph to merge facts and propose chains.

    Args:
        target: Target host, domain, or identifier (e.g. "example.com").
    """
    if error := scope_error(ctx, target):
        return {"success": False, "error": error}
    return consolidate_target_graph(target)
