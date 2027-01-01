"""The small-context profile: sizing, map-reduce compaction and agent memory."""

from __future__ import annotations

import os
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest

from strix.agents.factory import build_strix_agent
from strix.config.settings import ContextSettings
from strix.interface.cli_args import parse_arguments
from strix.llm import compaction, context_budget, lite, memory, skill_paging


if TYPE_CHECKING:
    from pathlib import Path


def _lite(monkeypatch: pytest.MonkeyPatch, window: int, **context: Any) -> None:
    monkeypatch.delenv("BLOODHUNTER_LITE_MODE", raising=False)
    settings = SimpleNamespace(
        context=ContextSettings(**context), llm=SimpleNamespace(model="local-model")
    )
    monkeypatch.setattr(lite, "load_settings", lambda: settings)
    monkeypatch.setattr(lite, "context_window", lambda _model: window)


def test_lite_turns_on_by_window_and_can_be_forced(monkeypatch: pytest.MonkeyPatch) -> None:
    _lite(monkeypatch, 42_000)
    assert lite.is_lite()
    _lite(monkeypatch, 200_000)
    assert not lite.is_lite()
    _lite(monkeypatch, 200_000, BLOODHUNTER_LITE_MODE=True)
    assert lite.is_lite()


def test_scaled_context_keeps_explicit_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    _lite(monkeypatch, 42_000, BLOODHUNTER_CONTEXT_KEEP_TOKENS=9_999)
    scaled = lite.scaled_context(lite.load_settings().context)

    assert scaled.keep_tokens == 9_999
    assert scaled.compact_buffer_tokens == 8_400
    assert scaled.tool_output_max_tokens == 2_000


@pytest.mark.parametrize("is_root", [True, False])
def test_lite_agent_fixed_overhead_is_small(monkeypatch: pytest.MonkeyPatch, is_root: bool) -> None:
    monkeypatch.setenv("BLOODHUNTER_LITE_MODE", "true")
    monkeypatch.setattr("strix.config.loader._cached", None)

    agent = build_strix_agent(is_root=is_root, is_whitebox=True, chat_completions_tools=True)
    tools = "".join(f"{t.name}{t.description}{t.params_json_schema}" for t in agent.tools)
    names = {t.name for t in agent.tools}

    assert context_budget.count_tokens("gpt-4o", str(agent.instructions) + tools) < 7_000
    assert {"remember", "recall", "create_vulnerability_report"} <= names
    assert ("finish_scan" if is_root else "agent_finish") in names


def test_memory_pins_and_searches(tmp_path: Path) -> None:
    memory.register("agent-1", tmp_path)

    assert memory.pin("agent-1", "admin token is abc123")
    memory.pin("agent-1", "admin token is abc123")
    memory.archive("agent-1", "GET /health 200\n" * 100 + "SQL error on /search?q=\n")

    assert memory.pinned("agent-1") == ["admin token is abc123"]
    assert "/search?q=" in memory.search("agent-1", "sql search", limit=1)[0]
    assert memory.search("agent-1", "nothinglikethis") == []


@pytest.mark.asyncio
async def test_map_reduce_reads_every_chunk(monkeypatch: pytest.MonkeyPatch) -> None:
    prompts: list[str] = []

    async def _summarize(_model: str, prompt: str, _max: int, _provider: Any = None) -> str:
        prompts.append(prompt)
        return "part"

    monkeypatch.setattr(compaction, "count_tokens", lambda _m, t: len(t))
    monkeypatch.setattr(compaction, "_summarize", _summarize)
    monkeypatch.setattr(compaction, "_summary_output_tokens", lambda _m: 100)
    text = "\n".join(f"finding-{i}-" + "x" * 40 for i in range(6))

    result = await compaction._map_reduce("m", text, 120, None)

    assert result is not None
    assert len(result) <= 120
    assert all(any(f"finding-{i}-" in p for p in prompts) for i in range(6))


def test_litemode_flag_forces_lite_without_touching_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _lite(monkeypatch, 200_000)
    monkeypatch.setattr(lite, "_forced_by_flag", False)
    monkeypatch.setattr("sys.argv", ["strix", "-t", "https://example.com", "--litemode"])

    parse_arguments()

    assert lite.is_lite()
    assert "BLOODHUNTER_LITE_MODE" not in os.environ


def test_skills_get_a_larger_cap_than_other_tool_output(monkeypatch: pytest.MonkeyPatch) -> None:
    _lite(monkeypatch, 42_000)
    assert lite.skill_output_bytes(51_200) == 10_500
    _lite(monkeypatch, 200_000)
    assert lite.skill_output_bytes(51_200) == 51_200


def test_long_skill_returns_the_matching_section() -> None:
    body = "# Intro\nbasics\n" + "".join(
        f"## {name}\n{name} detail " + "x " * 200 + "\n```\n# not a heading\n```\n"
        for name in ("Reflected", "Stored", "Blind")
    )

    picked = skill_paging.select_sections(body, "stored payload", 1_200)

    assert "Stored detail" in picked
    assert "Blind detail" not in picked
    assert "Blind" in picked.split("Other sections")[1]
    assert picked.count("```") % 2 == 0
    assert skill_paging.select_sections(body, "", 100_000) == body


def test_only_the_newest_skill_stays_in_context() -> None:
    def _pair(call_id: str, name: str, output: str) -> list[dict[str, Any]]:
        return [
            {"type": "function_call", "call_id": call_id, "name": name, "arguments": "{}"},
            {"type": "function_call_output", "call_id": call_id, "output": output},
        ]

    items = [
        *_pair("1", "load_skill", "## Skill: xss\n" + "a"),
        *_pair("2", "exec_command", "## Skill: not one"),
        *_pair("3", "load_skill", "## Skill: sqli\n" + "b"),
        *_pair("4", "load_skill", "load_skill: Invalid skill name"),
    ]

    paged = skill_paging.unload_old_skills(items)

    assert "unloaded" in paged[1]["output"]
    assert paged[3]["output"] == "## Skill: not one"
    assert paged[5]["output"].startswith("## Skill: sqli")
    assert len(paged) == len(items)


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize("chat_completions", [True, False])
def test_lite_builds_the_real_sandbox_tools(
    monkeypatch: pytest.MonkeyPatch, chat_completions: bool, strict: bool
) -> None:
    """The SDK's shell and image tools are subclasses with their own constructors."""
    monkeypatch.setenv("BLOODHUNTER_LITE_MODE", "true")
    agent = build_strix_agent(
        is_root=True, chat_completions_tools=chat_completions, strict_tool_schemas=strict
    )
    session = MagicMock()
    session.supports_pty.return_value = True

    tools = []
    for capability in agent.capabilities:
        capability.bind(session)
        tools.extend(capability.tools())
    by_name = {tool.name: tool for tool in tools}

    assert {"exec_command", "write_stdin", "view_image"} <= set(by_name)
    assert len(by_name["exec_command"].description) < 300


@pytest.mark.asyncio
async def test_lite_mode_enforces_one_active_subagent_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json  # noqa: PLC0415

    from agents.tool_context import ToolContext  # noqa: PLC0415

    from strix.core.agents import AgentCoordinator  # noqa: PLC0415
    from strix.tools.agents_graph import tools as graph_tools  # noqa: PLC0415

    monkeypatch.setenv("BLOODHUNTER_LITE_MODE", "true")
    coordinator = AgentCoordinator()
    await coordinator.register("root", name="Strix", parent_id=None)
    await coordinator.register("child-1", name="XSS Specialist", parent_id="root")
    await coordinator.set_status("child-1", "running")

    async def _fake_spawner(**_kwargs: Any) -> dict[str, Any]:
        return {"success": True, "agent_id": "child-2"}

    ctx = ToolContext(
        context={
            "coordinator": coordinator,
            "agent_id": "root",
            "spawn_child_agent": _fake_spawner,
        },
        tool_name="create_agent",
        tool_call_id="call_lite_1",
        tool_arguments="{}",
    )

    blocked = json.loads(
        await graph_tools.create_agent.on_invoke_tool(
            ctx,
            json.dumps({"name": "SQLi Specialist", "task": "Test SQLi"}),
        )
    )
    assert blocked["success"] is False
    assert "1 active sub-agent" in blocked["error"]
    assert blocked["agent_id"] is None

    await coordinator.set_status("child-1", "finished")
    allowed = json.loads(
        await graph_tools.create_agent.on_invoke_tool(
            ctx,
            json.dumps({"name": "SQLi Specialist", "task": "Test SQLi"}),
        )
    )
    assert allowed["success"] is True
    assert allowed["agent_id"] == "child-2"
