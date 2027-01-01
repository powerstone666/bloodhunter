"""Tests for multi-actor Identity-Diff differential replay."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from agents.tool_context import ToolContext

from strix.tools.proxy import identity_diff as idiff_mod
from strix.tools.proxy.rewrite_rules import REWRITE_REGISTRY_CONTEXT_KEY, RewriteRuleRegistry


def _ctx() -> ToolContext[Any]:
    return ToolContext(
        context={
            "caido_client": object(),
            REWRITE_REGISTRY_CONTEXT_KEY: RewriteRuleRegistry(),
        },
        tool_name="identity_diff",
        tool_call_id="call_1",
        tool_arguments="{}",
    )


@pytest.mark.asyncio
async def test_identity_diff_compares_actors_and_flags_idor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw_req = (
        b"GET /api/v1/orders/42 HTTP/1.1\r\n"
        b"Host: api.example.com\r\n"
        b"Authorization: Bearer user_a_token\r\n"
        b"\r\n"
    )
    fake_req = SimpleNamespace(
        request=SimpleNamespace(
            raw=raw_req,
            host="api.example.com",
            port=443,
            is_tls=True,
            method="GET",
            path="/api/v1/orders/42",
            query="",
        )
    )

    async def _fake_get_req(_client: Any, _req_id: str, part: str = "request") -> Any:  # noqa: ARG001
        return fake_req

    async def _fake_check_action(_ctx: Any, _tool: str, _args: Any) -> None:
        return None

    async def _fake_replay(_client: Any, *, raw: bytes, connection: Any) -> dict[str, Any]:  # noqa: ARG001
        text = raw.decode("utf-8")
        if "Bearer user_a_token" in text or "Bearer user_b_token" in text:
            body = '{"id":42,"owner":"alice","total":99}'
            status = "200 OK"
        else:
            body = '{"error":"unauthorized"}'
            status = "401 Unauthorized"
        raw_resp = (f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\n\r\n{body}").encode()
        return {"status": "DONE", "session_id": "s1", "elapsed_ms": 12, "response_raw": raw_resp}

    monkeypatch.setattr(idiff_mod.caido_api, "get_request_with_client", _fake_get_req)
    monkeypatch.setattr(idiff_mod.caido_api, "replay_send_raw", _fake_replay)
    monkeypatch.setattr(idiff_mod, "check_action", _fake_check_action)

    res_str = await idiff_mod.identity_diff.on_invoke_tool(
        _ctx(),
        json.dumps(
            {
                "request_id": "req-1",
                "actors": [
                    {"name": "user_a"},
                    {"name": "user_b", "headers": {"Authorization": "Bearer user_b_token"}},
                    {"name": "anon", "strip_auth": True},
                ],
            }
        ),
    )
    res = json.loads(res_str)
    assert res["success"] is True
    assert res["baseline"] == "user_a"
    by_actor = {r["actor"]: r for r in res["results"]}
    assert by_actor["user_b"]["diff"]["authz_signal"] == "identical_2xx_response"
    assert by_actor["user_b"]["diff"]["same_body_hash"] is True
    assert by_actor["anon"]["diff"]["authz_signal"] == "enforced_denied"
