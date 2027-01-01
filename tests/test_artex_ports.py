"""Tests for passive signals, egress guard, standards lookup, and perception helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from strix.core.passive_signals import (
    append_passive_signal_notice,
    detect_passive_signals,
    reset_passive_signals,
)
from strix.tools.knowledge.perception import compute_blindspots_and_chains, query_tool_catalog
from strix.tools.knowledge.primitives import fetch_primitives, save_primitive
from strix.tools.knowledge.standards import search_standards


if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture(autouse=True)
def _clean_state() -> None:
    reset_passive_signals()


def test_passive_signals_redacts_and_persists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("STRIX_KNOWLEDGE_DIR", str(tmp_path / "knowledge"))

    sample = (
        "Set-Cookie: sid=abc; Domain=.example.com\n"
        "Access-Control-Allow-Origin: *\n"
        "Access-Control-Allow-Credentials: true\n"
        "Found key AKIAIOSFODNN7EXAMPLE in bundle and http://169.254.169.254/latest/meta-data/\n"
    )
    sigs = detect_passive_signals("exec_command", sample)
    cats = {s["category"] for s in sigs}
    assert {"secret_exposure", "internal_service", "cors_quirk", "wildcard_cookie"} <= cats
    # Raw secret must never appear in signal summary
    assert all("AKIAIOSFODNN7EXAMPLE" not in s["summary"] for s in sigs)

    noticed = append_passive_signal_notice("exec_command", sample, target="example.com")
    assert "Passive signal detected:" in noticed
    # Second identical call is deduplicated
    assert append_passive_signal_notice("exec_command", sample, target="example.com") == sample

    prims = fetch_primitives("example.com")
    assert prims["count"] >= 4


def test_standards_lookup_wstg_attack_cwe() -> None:
    res = search_standards("SAML", source="wstg", limit=3)
    assert res["success"] is True
    assert res["count"] >= 1
    assert any("SAML" in r["name"] for r in res["results"])

    res_all = search_standards("CWE-918", source="cwe", limit=3)
    assert res_all["success"] is True


def test_perception_blindspots_and_tool_catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("STRIX_KNOWLEDGE_DIR", str(tmp_path / "knowledge"))

    save_primitive("example.com", "open_redirect", "open redirect on /sso", host="example.com")
    save_primitive("example.com", "oauth_quirk", "loose redirect_uri", host="example.com")

    report = compute_blindspots_and_chains("example.com")
    assert report["success"] is True
    assert len(report["chain_candidates"]) == 1

    tools = query_tool_catalog("jwt")
    assert tools["success"] is True
    assert any(t["name"] == "inspect_auth_token" for t in tools["tools"])
