"""Nodes and links for the viewer's knowledge graph.

Combines what this run observed (findings, tested surfaces, agents) with the
per-target knowledge store, which accumulates across runs. Read-only.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from contextlib import closing
from typing import TYPE_CHECKING, Any

from strix.core.paths import run_record_path
from strix.tools.knowledge.store import db_path_for, normalize_target_key


if TYPE_CHECKING:
    from pathlib import Path


logger = logging.getLogger(__name__)

_MAX_NODES = 900
_HOST = re.compile(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", re.IGNORECASE)
# Wording in scan notes that means a host did not answer. The store has no "dead" status.
_NO_ANSWER = re.compile(
    r"unreachable|no (?:http )?response|not resolv|does not resolve|nxdomain|"
    r"connection (?:refused|timed out)|\boffline\b|\bdead\b",
    re.IGNORECASE,
)
_STORE_STATES = {"tested": "earlier", "in_progress": "in_progress", "blocked": "unreachable"}
_HOST_STATES = ("finding", "tested", "earlier", "in_progress", "unchecked", "unreachable")


class _Graph:
    def __init__(self, max_nodes: int = _MAX_NODES) -> None:
        self.max_nodes = max_nodes
        # Host id -> (state from the knowledge store, scan notes).
        self.stored: dict[str, tuple[str, str]] = {}
        self.nodes: dict[str, dict[str, str]] = {}
        self.links: set[tuple[str, str, str]] = set()
        self.truncated = False

    def add(self, node_id: str, kind: str, label: str, detail: str = "") -> str | None:
        if node_id not in self.nodes:
            if len(self.nodes) >= self.max_nodes:
                self.truncated = True
                return None
            self.nodes[node_id] = {
                "id": node_id,
                "kind": kind,
                "label": label[:120],
                "detail": detail[:600],
                "state": "",
            }
        return node_id

    def link(self, source: str | None, target: str | None, relation: str) -> None:
        if source and target and source != target:
            self.links.add((source, target, relation))

    def host_for(self, text: str, fallback: str | None) -> str | None:
        """The already-known host node that ``text`` mentions, or ``fallback``."""
        for match in _HOST.findall(text):
            node_id = f"host:{match.lower()}"
            if node_id in self.nodes:
                return node_id
        return fallback

    def payload(self) -> dict[str, Any]:
        return {
            "nodes": list(self.nodes.values()),
            "links": [{"source": s, "target": t, "relation": r} for s, t, r in sorted(self.links)],
            "truncated": self.truncated,
        }


def _load(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _rows(conn: sqlite3.Connection, query: str, key: str) -> list[sqlite3.Row]:
    try:
        return conn.execute(query, (key,)).fetchall()
    except sqlite3.Error:
        # Older stores lack some tables; the rest of the graph is still useful.
        logger.debug("knowledge store query failed", exc_info=True)
        return []


def _add_store(graph: _Graph, target: str, root: str) -> None:
    db_path = db_path_for(target)
    if not db_path.is_file():
        return
    key = normalize_target_key(target)
    try:
        conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=2.0)
    except sqlite3.Error:
        logger.warning("could not open knowledge store for %s", key, exc_info=True)
        return
    with closing(conn):
        conn.row_factory = sqlite3.Row
        for row in _rows(conn, "SELECT * FROM subdomains WHERE target = ?", key):
            name = str(row["subdomain"]).lower()
            detail = " · ".join(str(row[c]) for c in ("status", "cdn_waf", "notes") if row[c])
            host = graph.add(f"host:{name}", "host", name, detail)
            graph.link(root, host, "has subdomain")
            if host:
                notes = str(row["notes"] or "")
                state = _STORE_STATES.get(str(row["status"]), "unchecked")
                if _NO_ANSWER.search(notes):
                    state = "unreachable"
                graph.stored[host] = (state, notes)
            for tech in str(row["tech"] or "").split(","):
                if tech.strip():
                    node = graph.add(f"tech:{tech.strip().lower()}", "technology", tech.strip())
                    graph.link(host, node, "runs")
        facts: dict[str, str] = {}
        for row in _rows(conn, "SELECT * FROM facts WHERE target = ?", key):
            subject, value = str(row["subject"]), str(row["value"])
            # A stored "finding" is an earlier scan's note, not one of this run's findings.
            category = str(row["category"])
            kind = "recorded_finding" if category == "finding" else category
            node = graph.add(f"fact:{row['id']}", kind, subject, f"{row['status']}: {value}")
            if node:
                facts[str(row["id"])] = node
                graph.link(graph.host_for(f"{subject} {value}", root), node, category)
        for row in _rows(conn, "SELECT * FROM edges WHERE target = ?", key):
            graph.link(
                facts.get(str(row["source_id"])),
                facts.get(str(row["target_id"])),
                str(row["relation"]),
            )


def _add_agents(graph: _Graph, run_dir: Path, first_root: str | None) -> None:
    agents = _load(run_dir / ".state" / "agents.json", {})
    names = agents.get("names") or {}
    parents = agents.get("parent_of") or {}
    for agent_id, name in names.items():
        graph.add(f"agent:{agent_id}", "agent", str(name))
    for agent_id in names:
        parent = parents.get(agent_id)
        if parent:
            graph.link(f"agent:{parent}", f"agent:{agent_id}", "started")
        else:
            graph.link(f"agent:{agent_id}", first_root, "scans")


def _add_findings(graph: _Graph, run_dir: Path, roots: list[str]) -> None:
    first_root = roots[0] if roots else None
    for finding in _load(run_dir / "vulnerabilities.json", []):
        if not isinstance(finding, dict):
            continue
        node = graph.add(
            f"finding:{finding.get('id')}",
            "finding",
            str(finding.get("title") or "Finding"),
            f"{finding.get('severity', '')}: {finding.get('endpoint') or ''}".strip(": "),
        )
        where = f"{finding.get('target') or ''} {finding.get('endpoint') or ''}"
        match = _HOST.search(where)
        host = first_root
        if match:
            name = match.group(0).lower()
            host = graph.add(f"host:{name}", "host", name)
            if f"host:{name}" not in roots:
                parent_root = next(
                    (r for r in roots if name.endswith("." + r.removeprefix("host:"))), None
                )
                if parent_root:
                    graph.link(parent_root, host, "has subdomain")
                else:
                    graph.link(first_root, host, "outside scope")
        graph.link(host, node, "vulnerable to")
        if finding.get("agent_id"):
            graph.link(f"agent:{finding['agent_id']}", node, "found")


def _add_surfaces(graph: _Graph, run_dir: Path, first_root: str | None) -> None:
    surfaces = _load(run_dir / ".state" / "coverage.json", {})
    for surface_id, entry in surfaces.items() if isinstance(surfaces, dict) else []:
        if not isinstance(entry, dict):
            continue
        surface = str(entry.get("surface") or "Surface")
        node = graph.add(
            f"surface:{surface_id}",
            "surface",
            surface,
            f"{entry.get('risk_area', '')}: {entry.get('outcome', '')}".strip(": "),
        )
        graph.link(graph.host_for(surface, first_root), node, "has surface")
        graph.link(f"agent:{entry.get('agent_id')}", node, "tested")


def _set_states(graph: _Graph, statuses: dict[str, Any]) -> None:
    """Mark each host, target and agent with how far the scan got with it."""
    found: set[str] = set()
    tested: set[str] = set()
    for source, target, _relation in graph.links:
        if target.startswith("finding:"):
            found.add(source)
        elif target.startswith("surface:"):
            tested.add(source)
    for node_id, node in graph.nodes.items():
        if node["kind"] in ("host", "target"):
            if node_id in found:
                node["state"] = "finding"
            elif node_id in tested:
                node["state"] = "tested"
            else:
                node["state"] = graph.stored.get(node_id, ("unchecked", ""))[0]
        elif node["kind"] == "agent":
            status = str(statuses.get(node_id.removeprefix("agent:"), ""))
            if status in ("running", "waiting"):
                node["state"] = "active"
            else:
                node["state"] = "done" if status == "completed" else "stopped"


def _build(run_dir: Path, max_nodes: int) -> _Graph:
    graph = _Graph(max_nodes)
    record = _load(run_record_path(run_dir), {})
    targets = [
        str(entry["original"])
        for entry in (record.get("targets_info") or [])
        if isinstance(entry, dict) and entry.get("original")
    ]
    roots: list[str] = []
    for target in targets:
        key = normalize_target_key(target)
        root = graph.add(f"host:{key}", "target", target)
        if root:
            roots.append(root)
    first_root = roots[0] if roots else None

    # Agents go in before the store so the node cap never drops them.
    _add_agents(graph, run_dir, first_root)
    for target in targets:
        _add_store(graph, target, f"host:{normalize_target_key(target)}")
    _add_findings(graph, run_dir, roots)
    _add_surfaces(graph, run_dir, first_root)

    # Drop links whose end never made it in (capped, or an unknown agent).
    graph.links = {
        link for link in graph.links if link[0] in graph.nodes and link[1] in graph.nodes
    }
    agents = _load(run_dir / ".state" / "agents.json", {})
    _set_states(graph, agents.get("statuses") or {})
    return graph


def read_knowledge_graph(run_dir: Path) -> dict[str, Any]:
    """The knowledge graph for one run, as ``{nodes, links, truncated}``."""
    return _build(run_dir, _MAX_NODES).payload()


def read_subdomain_coverage(run_dir: Path) -> dict[str, Any]:
    """How far testing got on every known subdomain of the run's targets."""
    graph = _build(run_dir, max_nodes=100_000)
    roots = [n["id"].removeprefix("host:") for n in graph.nodes.values() if n["kind"] == "target"]
    surfaces: dict[str, int] = {}
    findings: dict[str, int] = {}
    for source, target, _relation in graph.links:
        if target.startswith("surface:"):
            surfaces[source] = surfaces.get(source, 0) + 1
        elif target.startswith("finding:"):
            findings[source] = findings.get(source, 0) + 1

    hosts = []
    for node_id, node in graph.nodes.items():
        if node["kind"] not in ("host", "target"):
            continue
        name = node_id.removeprefix("host:")
        root = next((r for r in roots if name == r or name.endswith("." + r)), None)
        if root is None:
            continue  # coverage counts only what the targets put in scope
        hosts.append(
            {
                "name": name,
                "target": root,
                "state": node["state"],
                "surfaces": surfaces.get(node_id, 0),
                "findings": findings.get(node_id, 0),
                "note": graph.stored.get(node_id, ("", ""))[1][:300],
            }
        )
    hosts.sort(
        key=lambda h: (
            _HOST_STATES.index(str(h["state"])),
            -findings.get(f"host:{h['name']}", 0),
            str(h["name"]),
        )
    )
    return {"hosts": hosts}
