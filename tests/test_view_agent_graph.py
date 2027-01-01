"""Tests for turn count, findings filed, and cost telemetry in view_agent_graph."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from agents.tool_context import ToolContext

from strix.core.agents import AgentCoordinator
from strix.tools.agents_graph.tools import view_agent_graph


@pytest.mark.asyncio
async def test_view_agent_graph_includes_turns_findings_and_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    coordinator = AgentCoordinator()
    await coordinator.register("root", name="Root Agent", parent_id=None)
    await coordinator.register("w1", name="SQLi Worker", parent_id="root")
    await coordinator.register("w2", name="Stalled Recon", parent_id="root")

    fake_state = SimpleNamespace(
        get_existing_vulnerabilities=lambda: [{"id": "r1", "agent_id": "w1"}],
        llm_usage=SimpleNamespace(
            to_payload=lambda: {
                "agents": [
                    {"agent_id": "w1", "requests": 14, "cost": 0.42},
                    {"agent_id": "w2", "requests": 52, "cost": 1.35},
                ]
            }
        ),
        run_record={},
    )
    monkeypatch.setattr(
        "strix.tools.agents_graph.tools.get_global_report_state", lambda: fake_state
    )

    ctx = ToolContext(
        context={"coordinator": coordinator, "agent_id": "root"},
        tool_name="view_agent_graph",
        tool_call_id="c1",
        tool_arguments="{}",
    )
    raw = await view_agent_graph.on_invoke_tool(ctx, "{}")
    data = json.loads(raw)

    assert data["success"] is True
    assert "[turns=14, findings=1, $0.42]" in data["graph_structure"]
    assert "[turns=52, findings=0, $1.35]" in data["graph_structure"]
    assert data["agent_metrics"]["w2"] == {"turns": 52, "findings": 0, "cost_usd": 1.35}
