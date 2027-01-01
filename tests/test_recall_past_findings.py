"""Tests for cross-run finding recall and web_cache_attacks skill."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from strix.agents.factory import _BASE_TOOLS
from strix.skills import load_skills, validate_requested_skills
from strix.tools.memory.tool import _search_past_findings_impl, recall_past_findings


if TYPE_CHECKING:
    from pathlib import Path


def test_recall_past_findings_is_registered() -> None:
    assert recall_past_findings in _BASE_TOOLS


def test_search_past_findings_ranks_and_filters(tmp_path: Path) -> None:
    run1 = tmp_path / "run-1"
    run1.mkdir()
    (run1 / "vulnerabilities.json").write_text(
        json.dumps(
            [
                {
                    "title": "IDOR in /api/v2/orders",
                    "severity": "high",
                    "target": "https://api.example.com",
                    "endpoint": "/api/v2/orders",
                    "description": "Missing ownership check on order ID",
                },
                {
                    "title": "Verbose error on /health",
                    "severity": "low",
                    "target": "https://other.test",
                    "endpoint": "/health",
                    "description": "Stack trace leaked",
                },
            ]
        ),
        encoding="utf-8",
    )

    _record_targets(run1, "https://example.com")

    res = _search_past_findings_impl(
        "idor orders",
        target="example.com",
        runs_dir=tmp_path,
        scope=["https://example.com"],
    )
    assert res["success"] is True
    assert res["count"] == 1
    assert res["matches"][0]["run"] == "run-1"
    assert res["matches"][0]["severity"] == "high"


def _record_targets(run_dir: Path, url: str, kind: str = "web_application") -> None:
    key = "target_url" if kind == "web_application" else "target_repo"
    record = {"targets_info": [{"type": kind, "details": {key: url}, "original": url}]}
    (run_dir / "run.json").write_text(json.dumps(record), encoding="utf-8")


def _past_run(base: Path, name: str, url: str, kind: str = "web_application") -> None:
    run_dir = base / name
    run_dir.mkdir()
    (run_dir / "vulnerabilities.json").write_text(
        json.dumps([{"title": "IDOR", "target": url}]), encoding="utf-8"
    )
    _record_targets(run_dir, url, kind)


def _recalled(base: Path, scope: list[str]) -> set[str]:
    res = _search_past_findings_impl("idor", runs_dir=base, scope=scope, limit=25)
    return {match["run"] for match in res["matches"]}


def test_search_past_findings_never_crosses_targets(tmp_path: Path) -> None:
    _past_run(tmp_path, "same", "https://client-a.com/app")
    _past_run(tmp_path, "sub", "https://api.client-a.com")
    _past_run(tmp_path, "other", "https://client-b.com")
    _past_run(tmp_path, "lookalike", "https://evilclient-a.com")
    _past_run(tmp_path, "port", "http://client-a.com:8443")

    assert _recalled(tmp_path, ["https://client-a.com"]) == {"same", "sub"}
    assert _recalled(tmp_path, ["https://api.client-a.com"]) == {"sub"}
    assert _recalled(tmp_path, []) == set()


def test_search_past_findings_separates_repositories(tmp_path: Path) -> None:
    _past_run(tmp_path, "mine", "https://github.com/client-a/app", "repository")
    _past_run(tmp_path, "theirs", "https://github.com/client-b/app", "repository")

    assert _recalled(tmp_path, ["git@github.com:client-a/app.git"]) == {"mine"}
    assert _recalled(tmp_path, ["https://github.com"]) == set()


def test_search_past_findings_skips_runs_without_a_record(tmp_path: Path) -> None:
    _past_run(tmp_path, "unknown", "https://client-a.com")
    (tmp_path / "unknown" / "run.json").unlink()

    assert _recalled(tmp_path, ["https://client-a.com"]) == set()


def test_web_cache_poisoning_skill_loads() -> None:
    assert validate_requested_skills(["web_cache_poisoning"]) is None
    loaded = load_skills(["web_cache_poisoning"])
    assert "Cache Deception" in loaded["web_cache_poisoning"]
