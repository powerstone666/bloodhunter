"""Tests for deterministic small-model harness hints and validation guides."""

from __future__ import annotations

import json

from strix.core.harness_hints import append_actionable_hint, format_smart_validation_error


def test_actionable_hint_on_cloudflare_and_command_not_found() -> None:
    cf = append_actionable_hint("exec_command", "HTTP/2 403\ncf-ray: abc123\nJust a moment")
    assert "do NOT brute-force bypasses" in cf
    assert "blocked:<surface>" in cf

    cnf = append_actionable_hint("exec_command", "zsh:1: foo: command not found")
    assert "Tool missing in container" in cnf


def test_actionable_hint_on_proxy_tool_signals() -> None:
    id_diff = append_actionable_hint(
        "identity_diff", json.dumps({"potential_authz_issue": True, "diffs": ["status"]})
    )
    assert "Authz differential detected" in id_diff

    tamper = append_actionable_hint(
        "replay_tamper_suite", json.dumps({"headers_changed": ["X-Backend-Server"]})
    )
    assert "Tamper signal detected" in tamper


def test_format_smart_validation_error_includes_required_and_cvss_guide() -> None:
    msg = format_smart_validation_error(
        "create_vulnerability_report",
        [{"loc": ("cvss_breakdown",), "msg": "Field required"}],
        schema={
            "required": ["title", "cvss_breakdown"],
            "properties": {
                "title": {"type": "string"},
                "cvss_breakdown": {"type": "object"},
            },
        },
    )
    assert '"title": <string>' in msg
    assert '"cvss_breakdown": <object>' in msg
    assert "attack_vector(N/A/L/P)" in msg
