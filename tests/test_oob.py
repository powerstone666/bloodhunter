"""Tests for the passive OOB HTTP callback allocator and listener."""

from __future__ import annotations

import json
import socket
import struct
from typing import Any

import httpx
import pytest
from agents.tool_context import ToolContext

from strix.tools.oob.server import (
    ENV_OOB_HTTP_ADDR,
    ENV_OOB_MODE,
    ENV_OOB_PUBLIC_BASE_URL,
    OOB_REGISTRY_CONTEXT_KEY,
    OobConfig,
    OobRegistry,
)
from strix.tools.oob.tools import (
    allocate_oob_probe,
    list_oob_probes,
    poll_oob_interactions,
)


def _ctx(registry: OobRegistry | None) -> ToolContext[Any]:
    return ToolContext(
        context={OOB_REGISTRY_CONTEXT_KEY: registry} if registry is not None else {},
        tool_name="test",
        tool_call_id="call_1",
        tool_arguments="{}",
    )


def test_oob_config_from_env_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_OOB_MODE, raising=False)
    monkeypatch.delenv(ENV_OOB_HTTP_ADDR, raising=False)
    monkeypatch.delenv(ENV_OOB_PUBLIC_BASE_URL, raising=False)
    assert OobConfig.from_env() is None


def test_oob_config_from_env_rejects_query_or_userinfo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_OOB_HTTP_ADDR, "127.0.0.1:0")
    monkeypatch.setenv(ENV_OOB_PUBLIC_BASE_URL, "http://127.0.0.1:0?foo=bar")
    with pytest.raises(ValueError, match="query or fragment"):
        OobConfig.from_env()


def test_oob_registry_allocates_and_records_http_callbacks() -> None:
    registry = OobRegistry(OobConfig(addr="127.0.0.1:0", public_base_url="http://127.0.0.1:0"))
    registry.start()
    try:
        probe = registry.allocate_probe(
            "ssrf-test", origin_url="https://example.com/fetch", origin_method="POST"
        )
        assert probe.token.startswith("oob_")
        assert probe.callback_url.endswith(f"/{probe.token}")

        with httpx.Client(trust_env=False, timeout=5.0) as client:
            # Unknown path should return 200 ok without recording an interaction.
            resp_unknown = client.get(f"http://127.0.0.1:{registry.bound_port}/unknown_path")
            assert resp_unknown.status_code == 200
            assert registry.poll_interactions() == []

            # Callback to the allocated probe URL should be recorded and correlated.
            resp = client.get(
                f"{probe.callback_url}/step1?foo=1&bar=2",
                headers={"User-Agent": "oob-test-client/1.0"},
            )
            assert resp.status_code == 200
            assert resp.text == "ok\n"

        interactions = registry.poll_interactions(token=probe.token)
        assert len(interactions) == 1
        assert interactions[0]["label"] == "ssrf-test"
        assert interactions[0]["method"] == "GET"
        assert interactions[0]["query_keys"] == ["bar", "foo"]
        assert interactions[0]["user_agent"] == "oob-test-client/1.0"

        probes = registry.list_probes()
        assert len(probes) == 1
        assert probes[0]["hit_count"] == 1
    finally:
        registry.close()


@pytest.mark.asyncio
async def test_oob_tools_handle_unconfigured_and_configured() -> None:
    ctx_none = _ctx(None)
    res_unconf = await allocate_oob_probe.on_invoke_tool(ctx_none, json.dumps({"label": "xxe"}))
    assert res_unconf["enabled"] is False

    registry = OobRegistry(OobConfig(addr="127.0.0.1:0", public_base_url="http://127.0.0.1:0"))
    registry.start()
    try:
        ctx = _ctx(registry)
        alloc = await allocate_oob_probe.on_invoke_tool(ctx, json.dumps({"label": "xxe-probe"}))
        assert alloc["enabled"] is True
        token = alloc["token"]

        with httpx.Client(trust_env=False, timeout=5.0) as client:
            resp = client.get(alloc["callback_url"])
            assert resp.status_code == 200

        polled = await poll_oob_interactions.on_invoke_tool(ctx, json.dumps({"token": token}))
        assert polled["count"] == 1
        assert polled["interactions"][0]["label"] == "xxe-probe"

        listed = await list_oob_probes.on_invoke_tool(ctx, "{}")
        assert listed["count"] == 1
    finally:
        registry.close()


def _build_dns_query(qname: str, qtype: int = 1) -> bytes:
    header = struct.pack("!HHHHHH", 0x1234, 0x0100, 1, 0, 0, 0)
    labels = b"".join(
        bytes([len(part)]) + part.encode("ascii") for part in qname.split(".") if part
    )
    return header + labels + b"\x00" + struct.pack("!HH", qtype, 1)


def test_oob_dns_listener_records_dns_callbacks() -> None:
    registry = OobRegistry(OobConfig(dns_addr="127.0.0.1:0", dns_domain="oob.example.test"))
    registry.start()
    try:
        probe = registry.allocate_probe("dns-xxe")
        assert probe.callback_url is None
        assert probe.callback_dns == f"{probe.token}.oob.example.test"

        query = _build_dns_query(probe.callback_dns, qtype=1)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(5.0)
            sock.sendto(query, ("127.0.0.1", registry.bound_dns_port or 0))
            resp, _ = sock.recvfrom(512)
        assert resp[:2] == b"\x12\x34"

        interactions = registry.poll_interactions(token=probe.token)
        assert len(interactions) == 1
        assert interactions[0]["protocol"] == "dns"
        assert interactions[0]["method"] == "A"
        assert interactions[0]["path"] == probe.callback_dns
    finally:
        registry.close()
