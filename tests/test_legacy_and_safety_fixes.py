"""Settings from before the rename, old run records, consolidation and saved logins."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from strix.config import loader
from strix.core import runner
from strix.runtime import session_manager
from strix.tools.proxy import tools as proxy_tools


if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_old_setting_names_still_apply(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Loading mirrors old names into new ones. Registering each new name with
    # monkeypatch first makes it remove them again afterwards.
    for name in ("ACTION_APPROVALS", "TELEMETRY", "IMAGE"):
        monkeypatch.setenv(f"BLOODHUNTER_{name}", "")
        monkeypatch.delenv(f"BLOODHUNTER_{name}")
        monkeypatch.delenv(f"STRIX_{name}", raising=False)
    config = tmp_path / "cli-config.json"
    config.write_text(json.dumps({"env": {"STRIX_IMAGE": "local:1"}}), encoding="utf-8")
    monkeypatch.setattr(loader, "_override", config)
    monkeypatch.setattr(loader, "_cached", None)
    monkeypatch.setenv("STRIX_ACTION_APPROVALS", "true")
    monkeypatch.setenv("STRIX_TELEMETRY", "0")

    settings = loader.load_settings()

    assert settings.action_approvals.enabled is True
    assert settings.telemetry.enabled is False
    assert settings.runtime.image == "local:1"


def test_old_run_records_are_mounted_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "project" / "strix_runs" / "old").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)

    mounts = session_manager.build_bind_mounts(
        [{"source_path": str(tmp_path / "project"), "workspace_subdir": "project"}]
    )

    by_target = {m["target"]: m["read_only"] for m in mounts}
    assert by_target["/workspace/project/strix_runs"] is True


def test_consolidation_reads_the_scan_targets(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    monkeypatch.setattr(
        "strix.tools.knowledge.consolidate_target_graph",
        lambda target: seen.append(target) or {},
    )

    runner._consolidate_knowledge(
        {
            "targets": [
                {
                    "type": "web_application",
                    "details": {"target_url": "https://client-a.com"},
                    "original": "client-a.com",
                }
            ]
        }
    )

    assert seen == ["https://client-a.com"]


def test_saved_login_leaving_its_host_is_flagged(monkeypatch: pytest.MonkeyPatch) -> None:
    session = {
        "actor": "user_a",
        "target": "https://app.client-a.com",
        "headers": {"Authorization": "Bearer abcdef123456"},
        "cookies": {"sid": "cookie-value-1"},
    }
    monkeypatch.setattr(proxy_tools, "saved_sessions", lambda: [session])
    key = "captured_credentials_sent_to_another_host"

    for sent in ("Authorization: Bearer abcdef123456", "Cookie: sid=cookie-value-1"):
        away: dict[str, Any] = {}
        proxy_tools._flag_saved_logins(away, sent, "attacker.test")
        assert away[key]["captured_from"] == "app.client-a.com"

    home: dict[str, Any] = {}
    proxy_tools._flag_saved_logins(home, "Cookie: sid=cookie-value-1", "app.client-a.com")
    proxy_tools._flag_saved_logins(home, "GET / HTTP/1.1", "attacker.test")
    assert home == {}
