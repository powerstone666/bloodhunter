"""Tests for the deterministic skill, tool, and MCP recommendation engine."""

from __future__ import annotations

from strix.tools.load_skill.router import format_companion_hint, recommend


def test_recommend_wordpress_upload_pairs_companions_and_tools() -> None:
    res = recommend("wordpress woocommerce upload")
    assert "wordpress" in res["load_first"]
    assert "insecure_file_uploads" in res["load_first"]
    assert "php" in res["also_pair_with"]
    assert "wpscan" in res["tools_and_mcps"]


def test_recommend_llm_mcp_server() -> None:
    res = recommend("llm mcp server")
    assert "mcp_security" in res["load_first"]
    assert "llm_applications" in res["load_first"]
    assert "list_mcps" in res["tools_and_mcps"]


def test_recommend_banking_beneficiary_coupon() -> None:
    res = recommend("bank beneficiary transfer coupon")
    assert "business_logic" in res["load_first"]
    assert "race_conditions" in res["also_pair_with"]
    assert "replay_tamper_suite" in res["tools_and_mcps"]


def test_recommend_respects_already_loaded() -> None:
    res = recommend("firebase firestore", already_loaded=["firebase", "auth_login_testing"])
    assert "firebase" not in res["load_first"]
    assert "auth_login_testing" not in res["also_pair_with"]


def test_format_companion_hint_appends_related_skills_and_tools() -> None:
    hint = format_companion_hint(["firebase"])
    assert "Recommended next (auto-router):" in hint
    assert "auth_login_testing" in hint
    assert "identity_diff" in hint


def test_recommend_dead_end_routes_to_adversarial_simulation() -> None:
    res = recommend("stuck dead end no leads")
    assert "adversarial_simulation" in res["load_first"]


def test_recommend_does_not_false_match_rea_substring() -> None:
    res = recommend("llm reasoning trace stream read")
    assert "rea" not in res["load_first"]
    assert "llm_applications" in res["load_first"]
