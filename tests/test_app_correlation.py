"""Tests for cross-app relationship & weak-link pivot correlation map."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from strix.tools.knowledge.correlation import build_app_relationship_map, record_app_relation
from strix.tools.knowledge.subdomains import _ensure_subdomains_table
from strix.tools.knowledge.store import connect_db, db_path_for, normalize_target_key


if TYPE_CHECKING:
    from pathlib import Path


def test_app_relationship_map_ranks_weak_link_pivots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STRIX_KNOWLEDGE_DIR", str(tmp_path))
    target = "example.com"
    norm = normalize_target_key(target)

    with connect_db(db_path_for(target)) as conn:
        _ensure_subdomains_table(conn)
        conn.execute(
            "INSERT INTO subdomains (target, subdomain, status, cdn_waf, tech, notes, updated_at) "
            "VALUES (?, 'legacy.example.com', 'open', 'none', 'PHP', 'open signup', '2026-01-01')",
            (norm,),
        )
        conn.execute(
            "INSERT INTO subdomains (target, subdomain, status, cdn_waf, tech, notes, updated_at) "
            "VALUES (?, 'app.example.com', 'open', 'cloudflare', 'Next.js', '', '2026-01-01')",
            (norm,),
        )
        conn.commit()

    rec = record_app_relation(
        target=target,
        source_app="legacy.example.com",
        target_app="app.example.com",
        relation="shared_user_store",
        shared_value="auth.example.com",
        confidence="high",
        evidence="Account created on legacy logged into app.example.com",
    )
    assert rec["success"] is True
    assert rec["high_value"] is True

    graph = build_app_relationship_map(target)
    assert graph["success"] is True
    assert len(graph["weak_link_pivots"]) == 1
    pivot = graph["weak_link_pivots"][0]
    assert pivot["weak_entry"] == "legacy.example.com"
    assert pivot["strong_target"] == "app.example.com"
    assert pivot["relation"] == "shared_user_store"
    assert (
        "legacy.example.com --[shared_user_store: auth.example.com (high)]--> app.example.com"
        in graph["summary_graph"]
    )
