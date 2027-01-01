"""Tests for upgraded request modifications and replay_tamper_suite."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from agents.tool_context import ToolContext

from strix.agents.factory import _BASE_TOOLS
from strix.tools.proxy import caido_api, tamper
from strix.tools.proxy.rewrite_rules import REWRITE_REGISTRY_CONTEXT_KEY, RewriteRuleRegistry


def _ctx() -> ToolContext[Any]:
    return ToolContext(
        context={
            "caido_client": object(),
            REWRITE_REGISTRY_CONTEXT_KEY: RewriteRuleRegistry(),
        },
        tool_name="replay_tamper_suite",
        tool_call_id="call_tamper_1",
        tool_arguments="{}",
    )


def test_replay_tamper_suite_is_registered() -> None:
    assert tamper.replay_tamper_suite in _BASE_TOOLS


def test_apply_modifications_supports_tamper_fields() -> None:
    components = {
        "method": "POST",
        "url_path": "/api/v1/profile?debug=1&keep=yes",
        "headers": {
            "Host": "api.example.com",
            "Authorization": "Bearer secret",
            "X-CSRF-Token": "csrf123",
            "Cookie": "sid=abc; prefs=dark",
            "Content-Type": "application/json",
        },
        "body": json.dumps({"user": {"name": "alice", "role": "member"}, "active": True}),
    }
    out = caido_api.apply_modifications(
        components,
        {
            "method": "put",
            "remove_params": ["debug"],
            "params": {"v": "2"},
            "remove_headers": ["x-csrf-token"],
            "headers": {"authorization": "Bearer tampered"},
            "remove_cookies": ["prefs"],
            "json_patch": {"user": {"role": "admin"}},
        },
        "https://api.example.com/api/v1/profile?debug=1&keep=yes",
    )

    assert out["method"] == "PUT"
    assert "debug=1" not in out["url"]
    assert "keep=yes" in out["url"]
    assert "v=2" in out["url"]
    assert "X-CSRF-Token" not in out["headers"]
    assert out["headers"]["authorization"] == "Bearer tampered"
    assert "Authorization" not in out["headers"]
    assert out["headers"]["Cookie"] == "sid=abc"
    body = json.loads(out["body"])
    assert body == {"user": {"name": "alice", "role": "admin"}, "active": True}


@pytest.mark.asyncio
async def test_replay_tamper_suite_diffs_missing_headers_and_host_spoof(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw_req = (
        b"POST /api/v1/transfer HTTP/1.1\r\n"
        b"Host: api.example.com\r\n"
        b"Authorization: Bearer tok123\r\n"
        b"X-CSRF-Token: csrf123\r\n"
        b"Origin: https://api.example.com\r\n"
        b"\r\n"
        b'{"amount":10}'
    )
    fake_req = SimpleNamespace(
        request=SimpleNamespace(
            raw=raw_req,
            host="api.example.com",
            port=443,
            is_tls=True,
            method="POST",
            path="/api/v1/transfer",
            query="",
        )
    )

    async def _fake_get_req(_client: Any, _req_id: str, part: str = "request") -> Any:  # noqa: ARG001
        return fake_req

    async def _fake_check_action(_ctx: Any, _tool: str, _args: Any) -> None:
        return None

    async def _fake_replay(_client: Any, *, raw: bytes, connection: Any) -> dict[str, Any]:  # noqa: ARG001
        text = raw.decode("utf-8")
        if "Authorization:" not in text:
            status = "401 Unauthorized"
            body = '{"error":"missing auth"}'
        elif "X-CSRF-Token:" not in text:
            status = "200 OK"
            body = '{"ok":true,"note":"csrf not enforced"}'
        elif "X-Debug:" in text:
            status = "200 OK"
            extra_headers = "X-Backend-Server: 10.20.1.45:8080\r\n"
            body = '{"ok":true}'
        else:
            status = "200 OK"
            extra_headers = ""
            body = '{"ok":true}'
        if "X-Debug:" not in text:
            extra_headers = ""
        resp_raw = (
            f"HTTP/1.1 {status}\r\n{extra_headers}Content-Type: application/json\r\n\r\n{body}"
        ).encode()
        return {"status": "DONE", "session_id": "s1", "elapsed_ms": 8, "response_raw": resp_raw}

    monkeypatch.setattr(caido_api, "get_request_with_client", _fake_get_req)
    monkeypatch.setattr(caido_api, "replay_send_raw", _fake_replay)
    monkeypatch.setattr(tamper, "check_action", _fake_check_action)

    res_str = await tamper.replay_tamper_suite.on_invoke_tool(
        _ctx(),
        json.dumps(
            {
                "request_id": "req-1",
                "presets": ["missing_auth", "missing_csrf", "password_reset", "infra_headers"],
                "variants": [{"name": "custom_put", "method": "PUT"}],
            }
        ),
    )
    res = json.loads(res_str)
    assert res["success"] is True
    by_name = {r["variant"]: r for r in res["results"]}
    assert by_name["baseline"]["status_code"] == 200
    assert by_name["strip_all_auth"]["status_code"] == 401
    assert by_name["strip_all_auth"]["same_status"] is False
    assert by_name["strip_csrf_and_origin"]["status_code"] == 200
    assert by_name["strip_csrf_and_origin"]["same_body_hash"] is False
    assert by_name["reset_host_poison"]["status_code"] == 200
    assert (
        by_name["debug_and_trace_headers"]["headers_changed"]["X-Backend-Server"]
        == "10.20.1.45:8080"
    )
    assert by_name["custom_put"]["status_code"] == 200
