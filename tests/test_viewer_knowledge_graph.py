"""The viewer's knowledge graph payload."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from strix.interface.viewer.knowledge_graph import read_knowledge_graph, read_subdomain_coverage
from strix.tools.knowledge.store import connect_db, db_path_for


if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_graph_links_run_results_to_stored_knowledge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STRIX_KNOWLEDGE_DIR", str(tmp_path / "store"))
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "run.json").write_text(
        json.dumps({"targets_info": [{"original": "*.example.com"}]}), encoding="utf-8"
    )
    (run_dir / "vulnerabilities.json").write_text(
        json.dumps(
            [
                {"id": "v1", "title": "Open dump", "target": "https://api.example.com/db"},
                {"id": "v2", "title": "Off target", "target": "https://shop.elsewhere.net"},
            ]
        ),
        encoding="utf-8",
    )
    with connect_db(db_path_for("*.example.com")) as conn:
        conn.execute(
            "INSERT INTO facts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("f1", "example.com", "finding", "old note", "seen before", "open", None, "now"),
        )

    graph = read_knowledge_graph(run_dir)

    kinds = {node["id"]: node["kind"] for node in graph["nodes"]}
    links = {(link["source"], link["target"]) for link in graph["links"]}
    assert kinds["finding:v1"] == "finding"
    assert kinds["fact:f1"] == "recorded_finding"
    assert ("host:example.com", "host:api.example.com") in links
    assert ("host:api.example.com", "finding:v1") in links
    relations = {(link["target"], link["relation"]) for link in graph["links"]}
    assert ("host:shop.elsewhere.net", "outside scope") in relations

    states = {host["name"]: host["state"] for host in read_subdomain_coverage(run_dir)["hosts"]}
    assert states == {"api.example.com": "finding", "example.com": "unchecked"}


def test_graph_of_an_empty_run_is_empty(tmp_path: Path) -> None:
    assert read_knowledge_graph(tmp_path) == {"nodes": [], "links": [], "truncated": False}
