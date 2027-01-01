"""Tests for persistent per-target cross-run knowledge store."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from agents.tool_context import ToolContext

from strix.llm import memory
from strix.tools.knowledge.dreamer import run_dreamer_consolidation
from strix.tools.knowledge.store import (
    ENV_KNOWLEDGE_DIR,
    delete_target_fact,
    get_target_graph,
    link_target_facts,
    normalize_target_key,
    query_target_knowledge,
    record_attack_chain,
    record_target_fact,
)
from strix.tools.knowledge.subdomains import (
    checkpoint_knowledge_facts,
    get_subdomain_tracker,
    track_subdomains,
    update_subdomain_status,
)


_SCOPE = ["https://example.com", "https://bca.com", "https://xyz.com"]


def _ctx() -> ToolContext[Any]:
    return ToolContext(
        context={"authorized_target_values": _SCOPE},
        tool_name="test",
        tool_call_id="call_1",
        tool_arguments="{}",
    )


@pytest.mark.asyncio
async def test_knowledge_store_persists_upserts_queries_and_deletes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_KNOWLEDGE_DIR, str(tmp_path))
    ctx = _ctx()

    r1 = await record_target_fact.on_invoke_tool(
        ctx,
        json.dumps(
            {
                "target": "https://api.example.com/v1",
                "category": "endpoint",
                "subject": "POST /api/v1/orders",
                "value": "Accepts JSON order_id",
                "status": "open",
            }
        ),
    )
    assert r1["success"] is True
    fact_id = r1["fact"]["id"]

    # Upsert same (target, category, subject) updates status and value.
    r2 = await record_target_fact.on_invoke_tool(
        ctx,
        json.dumps(
            {
                "target": "api.example.com",
                "category": "endpoint",
                "subject": "POST /api/v1/orders",
                "value": "Verified IDOR across user_a/user_b",
                "status": "verified",
                "evidence": "req-42",
            }
        ),
    )
    assert r2["fact"]["status"] == "verified"

    q = await query_target_knowledge.on_invoke_tool(
        ctx,
        json.dumps({"target": "api.example.com", "status": "verified", "query": "IDOR"}),
    )
    assert q["count"] == 1
    assert q["facts"][0]["evidence"] == "req-42"

    d = await delete_target_fact.on_invoke_tool(
        ctx,
        json.dumps({"target": "api.example.com", "fact_id": fact_id}),
    )
    assert d["success"] is True

    q_after = await query_target_knowledge.on_invoke_tool(
        ctx, json.dumps({"target": "api.example.com"})
    )
    assert q_after["count"] == 0


@pytest.mark.asyncio
async def test_dual_graph_edges_chains_and_dreamer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_KNOWLEDGE_DIR, str(tmp_path))
    ctx = _ctx()
    target = "shop.example.com"

    # Record repeated concrete endpoints, two roles, and a verified SSRF + internal asset.
    e1 = await record_target_fact.on_invoke_tool(
        ctx,
        json.dumps(
            {
                "target": target,
                "category": "endpoint",
                "subject": "GET /api/orders/101",
                "value": "Order detail",
            }
        ),
    )
    await record_target_fact.on_invoke_tool(
        ctx,
        json.dumps(
            {
                "target": target,
                "category": "endpoint",
                "subject": "GET /api/orders/202",
                "value": "Order detail",
            }
        ),
    )
    r1 = await record_target_fact.on_invoke_tool(
        ctx,
        json.dumps(
            {"target": target, "category": "auth_role", "subject": "user_a", "value": "std"}
        ),
    )
    await record_target_fact.on_invoke_tool(
        ctx,
        json.dumps(
            {"target": target, "category": "auth_role", "subject": "user_b", "value": "std"}
        ),
    )
    await record_target_fact.on_invoke_tool(
        ctx,
        json.dumps(
            {
                "target": target,
                "category": "finding",
                "subject": "SSRF on /api/fetch",
                "value": "Verified outbound SSRF",
                "status": "verified",
            }
        ),
    )
    await record_target_fact.on_invoke_tool(
        ctx,
        json.dumps(
            {
                "target": target,
                "category": "asset",
                "subject": "169.254.169.254",
                "value": "Internal cloud metadata endpoint",
            }
        ),
    )

    edge_res = await link_target_facts.on_invoke_tool(
        ctx,
        json.dumps(
            {
                "target": target,
                "source_id": e1["fact"]["id"],
                "relation": "requires",
                "target_id": r1["fact"]["id"],
            }
        ),
    )
    assert edge_res["success"] is True

    chain_res = await record_attack_chain.on_invoke_tool(
        ctx,
        json.dumps(
            {
                "target": target,
                "title": "Manual checkout bypass",
                "steps": ["Skip payment step", "Confirm order"],
                "status": "open",
                "confidence": "high",
            }
        ),
    )
    assert chain_res["success"] is True

    # Add LFI + AI chatbot surface to verify lfi_to_secret_or_rce and ai_surface_oob_chain.
    await record_target_fact.on_invoke_tool(
        ctx,
        json.dumps(
            {
                "target": target,
                "category": "finding",
                "subject": "LFI on /api/download",
                "value": "Verified local file read via path traversal",
                "status": "verified",
            }
        ),
    )
    await record_target_fact.on_invoke_tool(
        ctx,
        json.dumps(
            {
                "target": target,
                "category": "technology",
                "subject": "AI Support Chatbot",
                "value": "RAG LLM assistant with MCP tool calling",
            }
        ),
    )

    # Run Dreamer consolidation: should parameterize /api/orders/{id} and synthesize chains.
    dream = await run_dreamer_consolidation.on_invoke_tool(ctx, json.dumps({"target": target}))
    assert dream["endpoints_normalized"] == 1
    assert dream["chains_synthesized"] >= 4
    assert dream["can_finish"] is False
    assert any(d["action"] == "pivot_surface" for d in dream["directives"])

    graph = await get_target_graph.on_invoke_tool(ctx, json.dumps({"target": target}))
    subjects = {f["subject"] for f in graph["facts"]}
    assert "GET /api/orders/{id}" in subjects
    assert len(graph["edges"]) == 1
    chain_titles = {c["title"] for c in graph["attack_chains"]}
    assert "Manual checkout bypass" in chain_titles
    assert "Multi-role IDOR/BOLA across parameterized endpoints" in chain_titles
    assert any("LFI to secret/config or RCE" in t for t in chain_titles)
    assert any("AI/LLM surface to OOB/tool-abuse chain" in t for t in chain_titles)


@pytest.mark.asyncio
async def test_subdomain_tracker_persists_markdown_and_pins_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_KNOWLEDGE_DIR, str(tmp_path))
    agent_id = "root_sub_test"
    memory.register(agent_id, tmp_path / "mem")
    ctx = ToolContext(
        context={"agent_id": agent_id, "authorized_target_values": _SCOPE},
        tool_name="test",
        tool_call_id="call_1",
        tool_arguments="{}",
    )

    res = await track_subdomains.on_invoke_tool(
        ctx,
        json.dumps(
            {
                "target": "example.com",
                "subdomains": ["api.example.com", "legacy.example.com", "dev.example.com"],
                "source": "subfinder+gau",
            }
        ),
    )
    assert res["success"] is True
    assert res["total"] == 3
    tracker_path = Path(res["tracker_file"])
    assert tracker_path.is_file()
    assert "legacy.example.com" in tracker_path.read_text(encoding="utf-8")

    upd = await update_subdomain_status.on_invoke_tool(
        ctx,
        json.dumps(
            {
                "target": "example.com",
                "subdomain": "api.example.com",
                "status": "tested",
                "tech": "Next.js",
                "cdn_waf": "cloudflare",
            }
        ),
    )
    assert upd["subdomain"]["status"] == "tested"

    # Re-tracking must not reset 'tested' back to 'unexplored'.
    await track_subdomains.on_invoke_tool(
        ctx,
        json.dumps({"target": "example.com", "subdomains": ["api.example.com"]}),
    )
    got = await get_subdomain_tracker.on_invoke_tool(
        ctx, json.dumps({"target": "example.com", "status": "unexplored"})
    )
    assert got["counts"]["tested"] == 1
    assert got["counts"]["unexplored"] == 2
    assert any("Subdomain tracker (example.com)" in p for p in memory.pinned(agent_id))
    cp_facts = checkpoint_knowledge_facts()
    assert any("Subdomains (example.com): 2 remaining" in f for f in cp_facts)


@pytest.mark.asyncio
async def test_checkpoint_knowledge_facts_scoped_to_active_scan_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    monkeypatch.setenv("STRIX_KNOWLEDGE_DIR", str(tmp_path))
    ctx = _ctx()

    await track_subdomains.on_invoke_tool(
        ctx, json.dumps({"target": "bca.com", "subdomains": ["old.bca.com"]})
    )
    await track_subdomains.on_invoke_tool(
        ctx, json.dumps({"target": "xyz.com", "subdomains": ["app.xyz.com"]})
    )

    fake_state = SimpleNamespace(
        run_record={
            "targets_info": [
                {"original": "https://xyz.com", "details": {"target_url": "https://xyz.com"}}
            ]
        }
    )
    monkeypatch.setattr("strix.report.state.get_global_report_state", lambda: fake_state)
    cp_facts = checkpoint_knowledge_facts()

    assert any("xyz.com" in f for f in cp_facts)
    assert not any("bca.com" in f for f in cp_facts)


@pytest.mark.asyncio
async def test_knowledge_tools_refuse_other_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_KNOWLEDGE_DIR, str(tmp_path))
    ctx = ToolContext(
        context={"authorized_target_values": ["https://client-a.com"]},
        tool_name="test",
        tool_call_id="call_1",
        tool_arguments="{}",
    )
    args = json.dumps({"target": "client-b.com"})

    for tool in (query_target_knowledge, get_target_graph, get_subdomain_tracker):
        result = await tool.on_invoke_tool(ctx, args)
        assert result["success"] is False
        assert "client-a.com" in result["error"]
    assert not list(tmp_path.iterdir())


def test_each_repository_has_its_own_database() -> None:
    first = normalize_target_key("https://github.com/client-a/app")
    assert first != normalize_target_key("https://github.com/client-b/app")
    assert first == normalize_target_key("https://github.com/client-a/app.git")
    assert normalize_target_key("https://api.example.com/v1") == "api.example.com"
