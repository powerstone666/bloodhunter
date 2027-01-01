"""Tests for byte-exact raw replay and synchronized HTTP races."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from agents.tool_context import ToolContext

from strix.agents.factory import _BASE_TOOLS, _PROXY_TOOLS
from strix.core.action_approvals import ACTION_APPROVAL_TOOLS
from strix.tools.proxy import wiretools


def _ctx(target: str) -> ToolContext[Any]:
    return ToolContext(
        context={"authorized_target_values": [target]},
        tool_name="wiretools",
        tool_call_id="call_wiretools_1",
        tool_arguments="{}",
    )


def test_wiretools_and_race_http_are_registered() -> None:
    names = {tool.name for tool in _BASE_TOOLS}
    assert {"wiretools", "race_http"} <= names
    assert wiretools.wiretools in _PROXY_TOOLS
    assert wiretools.race_http not in _PROXY_TOOLS
    assert {"wiretools", "race_http"} <= ACTION_APPROVAL_TOOLS


@pytest.mark.asyncio
async def test_wiretools_preserves_raw_bytes_and_returns_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = (
        "POST / HTTP/1.1\r\n"
        "Host: example.test\r\n"
        "Content-Length: 1\r\n"
        "Transfer-Encoding: chunked\r\n"
        "\r\n0\r\n\r\nX"
    )
    seen: dict[str, Any] = {}

    async def _allow(_ctx: Any, _name: str, _args: dict[str, Any]) -> None:
        return None

    async def _client(_ctx: Any) -> object:
        return object()

    async def _call(_client: Any, fn: Any) -> dict[str, Any]:
        return await fn(_client)

    async def _send(_client: Any, *, raw: bytes, connection: Any) -> dict[str, Any]:
        seen["raw"] = raw
        seen["connection"] = connection
        return {
            "status": "DONE",
            "session_id": "session-1",
            "elapsed_ms": 12,
            "response_raw": b"HTTP/1.1 400 Bad Request\r\n\r\n",
            "error": None,
        }

    monkeypatch.setattr(wiretools, "check_action", _allow)
    monkeypatch.setattr(wiretools, "_ctx_client", _client)
    monkeypatch.setattr(wiretools, "_call", _call)
    monkeypatch.setattr(wiretools.caido_api, "replay_send_raw", _send)

    result = json.loads(
        await wiretools.wiretools.on_invoke_tool(
            _ctx("https://example.test"),
            json.dumps({"url": "https://example.test/", "raw_request": raw}),
        )
    )

    assert result["success"] is True
    assert seen["raw"] == raw.encode("latin-1")
    assert seen["connection"].host == "example.test"
    assert seen["connection"].is_tls is True


@pytest.mark.asyncio
async def test_wiretools_rejects_out_of_scope_before_dispatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _must_not_send(*_args: Any, **_kwargs: Any) -> Any:
        pytest.fail("out-of-scope request reached Caido")

    monkeypatch.setattr(wiretools, "_ctx_client", _must_not_send)

    result = json.loads(
        await wiretools.wiretools.on_invoke_tool(
            _ctx("https://example.test"),
            json.dumps(
                {
                    "url": "https://other.invalid/",
                    "raw_request": "GET / HTTP/1.1\r\n\r\n",
                }
            ),
        )
    )

    assert result["success"] is False
    assert "not a target of this scan" in result["error"]


@pytest.mark.asyncio
async def test_race_http_rejects_out_of_scope_before_dispatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _must_not_run(_requests: Any) -> Any:
        pytest.fail("out-of-scope requests reached the race sender")

    monkeypatch.setattr(wiretools, "_run_race", _must_not_run)

    result = json.loads(
        await wiretools.race_http.on_invoke_tool(
            _ctx("https://example.test"),
            json.dumps(
                {
                    "raw_requests": [{"url": "https://other.invalid/"}],
                    "concurrency": 2,
                }
            ),
        )
    )

    assert result["success"] is False
    assert "not a target of this scan" in result["error"]


@pytest.mark.asyncio
async def test_race_http_synchronizes_bounded_requests_without_following_redirects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            status = 302 if self.path == "/redirect" else 201
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "http://out-of-scope.invalid/")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, _format: str, *_args: Any) -> None:
            return None

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"

    import subprocess
    import sys
    from pathlib import Path

    class _FakeExecResult:
        def __init__(self, proc: subprocess.CompletedProcess[str]) -> None:
            self.stdout = proc.stdout
            self.stderr = proc.stderr
            self._rc = proc.returncode

        def ok(self) -> bool:
            return self._rc == 0

    class _FakeSandboxSession:
        def __init__(self) -> None:
            self.written: dict[str, bytes] = {}
            self.exec_calls: list[tuple[str, ...]] = []

        async def write(self, path: Path, content: Any) -> None:
            raw = content.read()
            Path(path).write_bytes(raw)
            self.written[str(path)] = raw

        async def exec(self, *command: str, timeout: float | None = None, shell: bool = True) -> _FakeExecResult:
            assert shell is False
            self.exec_calls.append(tuple(command))
            proc = subprocess.run(
                [sys.executable, *command[1:]],
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return _FakeExecResult(proc)

    sandbox = _FakeSandboxSession()
    ctx = _ctx(base)
    ctx.context["sandbox_session"] = sandbox

    async def _allow(_ctx: Any, _name: str, _args: dict[str, Any]) -> None:
        return None

    monkeypatch.setattr(wiretools, "check_action", _allow)
    try:
        response = json.loads(
            await wiretools.race_http.on_invoke_tool(
                ctx,
                json.dumps(
                    {
                        "raw_requests": [
                            {
                                "url": f"{base}/race",
                                "method": "POST",
                                "body": "test",
                            }
                        ],
                        "concurrency": 3,
                    }
                ),
            )
        )
        redirected = json.loads(
            await wiretools.race_http.on_invoke_tool(
                ctx,
                json.dumps(
                    {
                        "raw_requests": [
                            {
                                "url": f"{base}/redirect",
                                "method": "POST",
                            }
                        ],
                        "concurrency": 2,
                    }
                ),
            )
        )
        missing_sandbox = json.loads(
            await wiretools.race_http.on_invoke_tool(
                _ctx(base),
                json.dumps(
                    {
                        "raw_requests": [
                            {
                                "url": f"{base}/race",
                                "method": "POST",
                                "body": "test",
                            }
                        ],
                        "concurrency": 2,
                    }
                ),
            )
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    assert len(sandbox.exec_calls) == 2
    assert response["success"] is True
    assert response["execution_scope"] == "sandbox"
    assert response["send_count"] == 3
    assert [item["status"] for item in response["results"]] == [201, 201, 201]
    assert [item["sync_mode"] for item in response["results"]] == ["last_byte"] * 3
    assert [item["status"] for item in redirected["results"]] == [302, 302]
    assert [item["sync_mode"] for item in redirected["results"]] == ["preconnect"] * 2
    assert missing_sandbox["success"] is False
    assert "sandbox session" in missing_sandbox["error"].lower()
