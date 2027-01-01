"""Build the JSON payloads the viewer SPA consumes from a run directory."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

from strix.core.paths import run_record_path
from strix.interface.tui.approval_history import read_approval_history
from strix.interface.tui.live_view import TuiLiveView


if TYPE_CHECKING:
    from pathlib import Path


logger = logging.getLogger(__name__)

_TERMINAL_STATUSES = {"completed", "stopped", "failed", "interrupted"}

_KNOWN_SEVERITIES = ("critical", "high", "medium", "low")


def severity_counts(vulns: list[Any]) -> dict[str, int]:
    """Bucket vulnerabilities into critical/high/medium/low counts.

    Mirrors the SPA's ``severityCounts``: severities are lowercased and
    trimmed, and anything outside the four known buckets (``info``,
    ``informational``, ``unknown``, missing, ...) folds into ``low`` so the
    shared UI renders cleanly.
    """
    counts = dict.fromkeys(_KNOWN_SEVERITIES, 0)
    for vuln in vulns:
        raw = vuln.get("severity") if isinstance(vuln, dict) else None
        severity = str(raw or "").lower().strip()
        if severity not in counts:
            severity = "low"
        counts[severity] += 1
    return counts


def build_run_state(run_dir: Path) -> dict[str, Any]:
    """Agent graph + full per-agent event/message stream.

    Reuses the shared ``TuiLiveView`` projection so the viewer and the TUI
    share one parser for ``agents.json`` + ``agents.db`` and never drift.
    """
    view = TuiLiveView()
    view.hydrate_from_run_dir(run_dir)
    metadata = _load_json(run_dir / ".state" / "agents.json", default={})
    metadata = metadata.get("metadata") if isinstance(metadata, dict) else None
    metadata = metadata if isinstance(metadata, dict) else {}
    return {
        # Skills preloaded at spawn never show up as tool calls, so send them along.
        "agents": [
            {**agent, "skills": (metadata.get(agent_id) or {}).get("skills") or []}
            for agent_id, agent in view.agents.items()
        ],
        "events": view.events,
        "approval_history": read_approval_history(run_dir),
    }


def read_run_summary(run_dir: Path) -> dict[str, Any]:
    """The ``run.json`` record plus a computed ``finished`` flag."""
    record = _load_json(run_record_path(run_dir), default={})
    if not isinstance(record, dict):
        record = {}
    status = record.get("status")
    finished = status in _TERMINAL_STATUSES and bool(record.get("end_time"))
    return {**record, "finished": finished}


def primary_target(record: dict[str, Any]) -> str | None:
    """The first target's original string from a run record, or None."""
    targets = record.get("targets_info")
    if isinstance(targets, list):
        for entry in targets:
            if isinstance(entry, dict):
                original = entry.get("original")
                if isinstance(original, str) and original:
                    return original
    return None


def read_vulnerabilities(run_dir: Path) -> list[Any]:
    """The ``vulnerabilities.json`` list (empty until a scan writes it)."""
    data = _load_json(run_dir / "vulnerabilities.json", default=[])
    return data if isinstance(data, list) else []


def read_report_markdown(run_dir: Path) -> str:
    """The executive report markdown (empty until a scan writes it)."""
    report_path = run_dir / "penetration_test_report.md"
    try:
        return report_path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _extract_coverage_arena(
    coverage_raw: dict[str, Any], seen_defenses: set[str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw_entries = coverage_raw.get("entries")
    if not isinstance(raw_entries, list):
        raw_entries = coverage_raw.get("surfaces")
    if not isinstance(raw_entries, list):
        raw_entries = []

    surfaces: list[dict[str, Any]] = []
    defenses: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw_entries):
        if not isinstance(entry, dict):
            continue
        surface = str(entry.get("surface") or entry.get("endpoint") or entry.get("target") or "")
        vuln_class = str(entry.get("vuln_class") or entry.get("category") or "")
        outcome = str(entry.get("outcome") or entry.get("status") or "in_progress")
        control = str(entry.get("control") or entry.get("defense") or "").strip()
        surfaces.append(
            {
                "id": str(entry.get("id") or f"surface-{idx}"),
                "surface": surface,
                "vuln_class": vuln_class,
                "outcome": outcome,
                "control": control,
                "agent_id": entry.get("agent_id"),
                "agent_name": entry.get("agent_name"),
                "notes": str(entry.get("notes") or "")[:300],
            }
        )
        if control and control.lower() not in seen_defenses:
            seen_defenses.add(control.lower())
            defenses.append(
                {
                    "label": control[:120],
                    "surface": surface,
                    "outcome": outcome,
                    "source": "coverage",
                }
            )
    return surfaces, defenses


def _extract_threat_model_arena(
    tm_raw: Any, seen_defenses: set[str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(tm_raw, dict):
        return [], []
    defenses: list[dict[str, Any]] = []
    threat_models: list[dict[str, Any]] = []
    for target, model in tm_raw.items():
        if not isinstance(model, dict):
            continue
        for line in str(model.get("content") or "").splitlines():
            stripped = line.strip()
            if "enforcement:" not in stripped.lower():
                continue
            label = stripped.split(":", 1)[-1].strip(" -*`")
            if label and label.lower() not in seen_defenses:
                seen_defenses.add(label.lower())
                defenses.append(
                    {
                        "label": label[:120],
                        "surface": str(target),
                        "outcome": "enforced",
                        "source": "threat_model",
                    }
                )
        threat_models.append(
            {
                "target": str(target),
                "written_at": model.get("written_at"),
                "carried_over": bool(model.get("carried_over")),
            }
        )
    return defenses, threat_models


def read_arena_data(run_dir: Path) -> dict[str, Any]:
    """Coverage surfaces, observed app defenses, and threat-model metadata for the Arena view."""
    coverage_raw = _load_json(run_dir / "coverage.json", default=None)
    if not isinstance(coverage_raw, dict):
        coverage_raw = _load_json(run_dir / ".state" / "coverage.json", default={})
    if not isinstance(coverage_raw, dict):
        coverage_raw = {}

    summary = coverage_raw.get("summary") if isinstance(coverage_raw.get("summary"), dict) else {}
    seen_defenses: set[str] = set()
    surfaces, cov_defenses = _extract_coverage_arena(coverage_raw, seen_defenses)
    tm_raw = _load_json(run_dir / ".state" / "threat_models.json", default={})
    tm_defenses, threat_models = _extract_threat_model_arena(tm_raw, seen_defenses)
    return {
        "summary": summary,
        "surfaces": surfaces,
        "defenses": [*cov_defenses, *tm_defenses][:24],
        "threat_models": threat_models,
    }


def _load_json(path: Path, *, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


__all__ = [
    "build_run_state",
    "primary_target",
    "read_arena_data",
    "read_report_markdown",
    "read_run_summary",
    "read_vulnerabilities",
    "severity_counts",
]
