"""Tests for isolated /workspace/.artifacts path translation for rea MCP calls."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from strix.tools.mcp.agent_tools import _translate_artifact_value


if TYPE_CHECKING:
    from pathlib import Path


def test_translate_artifact_value_maps_isolated_run_dir(tmp_path: Path) -> None:
    root = (tmp_path / "artifacts").resolve()
    root.mkdir()

    translated = _translate_artifact_value(
        {"path": "/workspace/.artifacts/bundles/app.js", "other": "/etc/passwd"},
        root,
    )
    assert translated == {
        "path": str(root / "bundles" / "app.js"),
        "other": "/etc/passwd",
    }


def test_translate_artifact_value_blocks_traversal_escape(tmp_path: Path) -> None:
    root = (tmp_path / "artifacts").resolve()
    root.mkdir()

    with pytest.raises(ValueError, match="escapes isolated run directory"):
        _translate_artifact_value({"path": "/workspace/.artifacts/../../etc/passwd"}, root)


def test_translate_artifact_value_blocks_non_artifact_host_paths(tmp_path: Path) -> None:
    root = (tmp_path / "artifacts").resolve()
    root.mkdir()

    with pytest.raises(ValueError, match="Host-mode rea only accepts paths"):
        _translate_artifact_value({"path": "/tmp/bundle.js"}, root)


def test_build_sandbox_rea_request_uses_docker_exec(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from strix.core.runner import _build_sandbox_rea_request

    session = SimpleNamespace(_inner=SimpleNamespace(state=SimpleNamespace(container_id="abc123")))

    monkeypatch.delenv("BLOODHUNTER_REA_IN_SANDBOX", raising=False)
    monkeypatch.delenv("STRIX_REA_IN_SANDBOX", raising=False)
    assert _build_sandbox_rea_request(session) is None

    monkeypatch.setenv("BLOODHUNTER_REA_IN_SANDBOX", "1")
    req = _build_sandbox_rea_request(session)
    assert req is not None
    assert req.config.name == "rea"
    assert req.config.transport == "stdio"
    assert req.config.command == "docker"
    assert req.config.args == ["exec", "-i", "abc123", "rea-agents", "mcp"]
