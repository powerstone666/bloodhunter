"""Endpoints seen in traffic, checked against the coverage ledger."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest
from agents.tool_context import ToolContext

from strix.report.coverage import build_coverage_document
from strix.report.endpoints import (
    endpoint_coverage,
    endpoint_from_request,
    load_inventory,
    merge_inventory,
    normalize_path,
)
from strix.tools.coverage import tools as coverage_tools
from strix.tools.proxy import tools as proxy_tools


if TYPE_CHECKING:
    from pathlib import Path


def _row(method: str, path: str, host: str = "client-a.com") -> dict[str, str]:
    return {"method": method, "host": host, "path": path}


def test_identifiers_collapse_into_one_route() -> None:
    assert normalize_path("/api/orders/101?x=1") == "/api/orders/{id}"
    assert normalize_path("/api/orders/{orderId}/") == "/api/orders/{id}"
    assert normalize_path("/u/123e4567-e89b-12d3-a456-426614174000") == "/u/{id}"


def test_static_files_and_preflights_are_not_endpoints() -> None:
    assert endpoint_from_request("GET", "a.com", 443, "/app.js", is_tls=True) is None
    assert endpoint_from_request("OPTIONS", "a.com", 443, "/api", is_tls=True) is None
    row = endpoint_from_request("get", "A.com", 8080, "/api", is_tls=False)
    assert row == _row("GET", "/api", "a.com:8080")


def test_only_matching_rows_count_as_tested() -> None:
    inventory = [
        _row("GET", "/api/orders/{id}"),
        _row("DELETE", "/api/orders/{id}"),
        _row("POST", "/login"),
        _row("GET", "/health"),
        _row("GET", "/health", "api.client-a.com"),
    ]
    entries = [
        {"surface": "GET /api/orders/101", "outcome": "ruled_out"},
        {"surface": "POST https://client-a.com/login", "outcome": "needs_follow_up"},
        {"surface": "/health", "outcome": "no_issue_found"},
        {"surface": "admin dashboard", "outcome": "no_issue_found"},
    ]

    result = endpoint_coverage(inventory, entries)

    assert result["tested"] == ["GET client-a.com/api/orders/{id}"]
    assert result["open"] == ["POST client-a.com/login"]
    # DELETE was never recorded, and a bare /health is ambiguous across two hosts.
    assert len(result["untested"]) == 3


def test_coverage_document_reports_untested_endpoints(tmp_path: Path) -> None:
    merge_inventory(tmp_path, [_row("GET", "/a")])
    inventory = merge_inventory(tmp_path, [_row("GET", "/a"), _row("GET", "/b")])
    assert load_inventory(tmp_path) == inventory
    assert len(inventory) == 2

    document = build_coverage_document(
        run_record={"status": "completed"},
        entries=[{"surface": "GET /a", "outcome": "no_issue_found"}],
        agent_graph={},
        vulnerability_reports=[],
        endpoints=inventory,
    )

    assert document["endpoints"]["untested"] == ["GET client-a.com/b"]
    assert any(gap["kind"] == "untested_endpoints" for gap in document["gaps"])


def _edge(host: str, path: str, status: int = 200) -> Any:
    request = SimpleNamespace(method="GET", host=host, port=443, path=path, is_tls=True)
    return SimpleNamespace(
        node=SimpleNamespace(request=request, response=SimpleNamespace(status_code=status))
    )


@pytest.mark.asyncio
async def test_tool_reads_every_page_and_keeps_in_scope_hosts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages = [
        [_edge("client-a.com", "/one"), _edge("other.test", "/x")],
        [_edge("api.client-a.com", "/two"), _edge("client-a.com", "/gone", 404)],
    ]

    async def _call(_client: Any, _operation: Any) -> Any:
        edges = pages.pop(0)
        info = SimpleNamespace(has_next_page=bool(pages), end_cursor="c")
        return SimpleNamespace(edges=edges, page_info=info)

    async def _client(_ctx: Any) -> object:
        return object()

    monkeypatch.setattr(proxy_tools, "_call", _call)
    monkeypatch.setattr(proxy_tools, "_ctx_client", _client)
    monkeypatch.setattr(coverage_tools, "_coverage_path", tmp_path / "coverage.json")
    monkeypatch.setattr(coverage_tools, "_coverage_storage", {})
    ctx = ToolContext(
        context={"authorized_target_values": ["https://client-a.com"]},
        tool_name="list_untested_endpoints",
        tool_call_id="call_1",
        tool_arguments="{}",
    )

    result = json.loads(await coverage_tools.list_untested_endpoints.on_invoke_tool(ctx, "{}"))

    assert result["untested"] == ["GET api.client-a.com/two", "GET client-a.com/one"]
