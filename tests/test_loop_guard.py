"""Tests for the deterministic per-agent repeated-call loop guard."""

from __future__ import annotations

from strix.core.loop_guard import check_loop_guard, reset_loop_guard


def test_loop_guard_blocks_fourth_identical_call_and_normalizes_json() -> None:
    reset_loop_guard()
    assert check_loop_guard("a1", "repeat_request", '{"url": "https://x", "method": "GET"}') is None
    assert check_loop_guard("a1", "repeat_request", '{"method": "GET", "url": "https://x"}') is None
    assert check_loop_guard("a1", "repeat_request", '{"url": "https://x", "method": "GET"}') is None

    blocked = check_loop_guard("a1", "repeat_request", '{"url": "https://x", "method": "GET"}')
    assert blocked is not None
    assert "Loop guard triggered" in blocked
    assert "repeat_request" in blocked


def test_loop_guard_isolates_agents_and_exempts_polling_tools() -> None:
    reset_loop_guard()
    for _ in range(5):
        assert check_loop_guard("a1", "wait_for_agents", "{}") is None
        assert check_loop_guard("a1", "view_agent_graph", "{}") is None

    for _ in range(3):
        assert check_loop_guard("a1", "web_search", '{"query": "cve"}') is None
    # Different agent is unaffected.
    assert check_loop_guard("a2", "web_search", '{"query": "cve"}') is None
