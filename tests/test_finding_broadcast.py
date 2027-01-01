"""Tests for non-interrupting verified-finding broadcast across active agents."""

from __future__ import annotations

import pytest

from strix.core.agents import AgentCoordinator
from strix.tools.reporting.tool import _broadcast_finding


@pytest.mark.asyncio
async def test_broadcast_delivers_to_active_peers_excluding_reporter() -> None:
    coordinator = AgentCoordinator()
    await coordinator.register("reporter", name="SQLi Agent", parent_id="root")
    await coordinator.register("peer-1", name="Auth Agent", parent_id="root")
    await coordinator.register("peer-2", name="Recon Agent", parent_id="root")
    await coordinator.set_status("peer-2", "waiting")
    await coordinator.register("done-1", name="Old Agent", parent_id="root")
    await coordinator.set_status("done-1", "completed")

    await _broadcast_finding(
        context={"coordinator": coordinator},
        report_id="abcdef123456",
        title="SQL Injection in /api/search",
        severity="high",
        target="https://example.com",
        endpoint="/api/search",
        reporter_id="reporter",
        reporter_name="SQLi Agent",
    )

    assert len(coordinator.runtimes["reporter"].mailbox) == 0
    assert len(coordinator.runtimes["done-1"].mailbox) == 0
    assert len(coordinator.runtimes["peer-1"].mailbox) == 1
    assert len(coordinator.runtimes["peer-2"].mailbox) == 1

    msg = coordinator.runtimes["peer-1"].mailbox[0]
    assert msg["type"] == "finding_broadcast"
    assert "HIGH" in msg["content"]
    assert "SQL Injection in /api/search" in msg["content"]
    assert "Do NOT re-test or duplicate" in msg["content"]


@pytest.mark.asyncio
async def test_broadcast_noops_without_coordinator() -> None:
    await _broadcast_finding(
        context={},
        report_id="12345678",
        title="XSS",
        severity="medium",
        target="https://example.com",
        endpoint="/x",
        reporter_id="a1",
        reporter_name="Agent 1",
    )
