"""Tests for security primitives store, chain candidates, and API surface snapshots."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from strix.agents.prompt import render_system_prompt
from strix.tools.knowledge.primitives import fetch_primitives, save_primitive
from strix.tools.knowledge.snapshots import compute_surface_diff, save_surface_snapshot


if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("STRIX_KNOWLEDGE_DIR", str(tmp_path / "knowledge"))
    return tmp_path


def test_primitives_upsert_and_chain_candidates(isolated_home: Path) -> None:
    _ = isolated_home
    r1 = save_primitive(
        "https://app.example.com",
        "open_redirect",
        "Unvalidated next= parameter on /sso",
        host="app.example.com",
        endpoint="/sso",
    )
    assert r1["success"] is True

    # Upsert same key keeps count at 1
    r1_dup = save_primitive(
        "https://app.example.com",
        "open_redirect",
        "Unvalidated next= parameter on /sso",
        host="app.example.com",
        evidence="302 Location: https://evil.test",
    )
    assert r1_dup["success"] is True

    r2 = save_primitive(
        "https://app.example.com",
        "oauth_quirk",
        "redirect_uri allows arbitrary path under subdomain",
        host="app.example.com",
        endpoint="/oauth/authorize",
    )
    assert r2["success"] is True

    res = fetch_primitives("app.example.com")
    assert res["count"] == 2
    assert len(res["chain_candidates"]) == 1
    cand = res["chain_candidates"][0]
    assert cand["same_host"] is True
    assert set(cand["categories"]) == {"open_redirect", "oauth_quirk"}


def test_surface_snapshot_and_diff(isolated_home: Path) -> None:
    _ = isolated_home
    assert compute_surface_diff("example.com", host="api.example.com")["comparable"] is False

    first = save_surface_snapshot(
        "example.com",
        host="api.example.com",
        routes=["/api/v1/users", "/api/v1/old"],
        params=["page", "limit"],
        bundles={"main.js": "hash_v1", "vendor.js": "vendor_v1"},
        label="week-1",
    )
    assert first["success"] is True
    assert "diff_vs_previous" not in first

    second = save_surface_snapshot(
        "example.com",
        host="api.example.com",
        routes=["/api/v1/users", "/api/v2/billing"],
        params=["page", "limit", "coupon"],
        bundles={"main.js": "hash_v2", "vendor.js": "vendor_v1", "billing.js": "bill_v1"},
        label="week-2",
    )
    assert second["success"] is True
    diff = second["diff_vs_previous"]
    assert diff["has_changes"] is True
    assert diff["new_routes"] == ["/api/v2/billing"]
    assert diff["removed_routes"] == ["/api/v1/old"]
    assert diff["new_params"] == ["coupon"]
    assert diff["new_bundles"] == ["billing.js"]
    assert diff["changed_bundles"] == ["main.js"]

    fetched = compute_surface_diff("example.com", host="api.example.com")
    assert fetched["comparable"] is True
    assert fetched["new_routes"] == ["/api/v2/billing"]


def test_root_prompt_includes_new_tools() -> None:
    rendered = render_system_prompt(is_root=True)
    assert "record_primitive" in rendered
    assert "snapshot_api_surface" in rendered
    assert "Chain Synthesizer" in rendered
