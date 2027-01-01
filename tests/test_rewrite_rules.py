"""Tests for HTTP proxy rewrite rules."""

from __future__ import annotations

import json
from typing import Any

import pytest
from agents.tool_context import ToolContext

from strix.tools.proxy.rewrite_rules import (
    REWRITE_REGISTRY_CONTEXT_KEY,
    RewriteRuleRegistry,
    add_rewrite_rule,
    list_rewrite_rules,
    remove_rewrite_rule,
)


def _ctx(registry: RewriteRuleRegistry) -> ToolContext[Any]:
    return ToolContext(
        context={REWRITE_REGISTRY_CONTEXT_KEY: registry},
        tool_name="test",
        tool_call_id="call_1",
        tool_arguments="{}",
    )


def test_rewrite_registry_header_query_body_path() -> None:
    reg = RewriteRuleRegistry()
    reg.add_rule(name="set-tenant", target="header", action="set", key="X-Tenant-Id", value="t2")
    reg.add_rule(name="drop-csrf", target="header", action="remove", key="X-Csrf-Token")
    reg.add_rule(name="set-page", target="query", action="set", key="page", value="2")
    reg.add_rule(name="swap-role", target="body", action="replace", key='"user"', value='"admin"')
    reg.add_rule(
        name="v2-path",
        target="path",
        action="replace",
        key="/v1/",
        value="/v2/",
        host_pattern=r"^api\.example\.com$",
    )

    url, headers, body = reg.apply(
        url="https://api.example.com/v1/users?page=1",
        headers={"X-Tenant-Id": "t1", "X-Csrf-Token": "abc", "Accept": "application/json"},
        body='{"role":"user"}',
    )
    assert url == "https://api.example.com/v2/users?page=2"
    assert headers == {"Accept": "application/json", "X-Tenant-Id": "t2"}
    assert body == '{"role":"admin"}'

    # Host filter should skip /v1/ -> /v2/ for other hosts.
    other_url, _, _ = reg.apply(
        url="https://other.example.com/v1/users",
        headers={},
        body="",
    )
    assert other_url == "https://other.example.com/v1/users?page=2"


@pytest.mark.asyncio
async def test_rewrite_rule_tools_lifecycle() -> None:
    reg = RewriteRuleRegistry()
    ctx = _ctx(reg)

    added = await add_rewrite_rule.on_invoke_tool(
        ctx,
        json.dumps(
            {
                "name": "add-hdr",
                "target": "header",
                "action": "set",
                "key": "X-Debug",
                "value": "1",
            }
        ),
    )
    assert added["success"] is True
    rule_id = added["rule"]["id"]

    listed = await list_rewrite_rules.on_invoke_tool(ctx, "{}")
    assert listed["count"] == 1

    removed = await remove_rewrite_rule.on_invoke_tool(ctx, json.dumps({"rule_id": rule_id}))
    assert removed["success"] is True
    assert reg.list_rules() == []


def test_rewrite_registry_from_env_seeds_user_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIX_USER_AGENT", "BugBounty-imran")
    reg = RewriteRuleRegistry.from_env()
    _, headers, _ = reg.apply(
        url="https://api.example.com/v1/me",
        headers={"User-Agent": "python-requests/2.31", "Accept": "application/json"},
        body="",
    )
    assert headers["User-Agent"] == "BugBounty-imran"
