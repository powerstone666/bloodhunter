"""JS bundle & API surface snapshot/diff tracking across scans.

On mature bug bounty targets, the best findings often live in newly shipped
endpoints, parameters, or client bundles. Storing lightweight snapshots in the
per-target SQLite knowledge DB lets later runs immediately highlight what
changed since the previous scan.
"""

from __future__ import annotations

import json
import secrets
import threading
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from agents import RunContextWrapper, function_tool

from strix.tools.knowledge.store import connect_db, db_path_for, normalize_target_key
from strix.tools.nullish import clean_optional


if TYPE_CHECKING:
    import sqlite3


_SNAP_LOCK = threading.RLock()


def _ensure_snapshots_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS surface_snapshots (
            id TEXT PRIMARY KEY,
            target TEXT NOT NULL,
            host TEXT NOT NULL DEFAULT '',
            label TEXT NOT NULL DEFAULT '',
            bundles_json TEXT NOT NULL DEFAULT '{}',
            routes_json TEXT NOT NULL DEFAULT '[]',
            params_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_surface_snapshots_target "
        "ON surface_snapshots(target, host, created_at)"
    )


def _norm_list(values: list[str] | None, *, max_items: int = 2000) -> list[str]:
    if not values:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for raw in values:
        val = str(raw or "").strip()
        if not val or val in seen:
            continue
        seen.add(val)
        out.append(val[:300])
        if len(out) >= max_items:
            break
    return sorted(out)


def _norm_bundles(bundles: dict[str, str] | None, *, max_items: int = 500) -> dict[str, str]:
    if not bundles:
        return {}
    out: dict[str, str] = {}
    for key, val in list(bundles.items())[:max_items]:
        k = str(key or "").strip()[:300]
        if k:
            out[k] = str(val or "").strip()[:128]
    return dict(sorted(out.items()))


def _compute_diff(prev: dict[str, Any], curr: dict[str, Any]) -> dict[str, Any]:
    prev_routes = set(json.loads(prev.get("routes_json") or "[]"))
    curr_routes = set(json.loads(curr.get("routes_json") or "[]"))
    prev_params = set(json.loads(prev.get("params_json") or "[]"))
    curr_params = set(json.loads(curr.get("params_json") or "[]"))
    prev_bundles: dict[str, str] = json.loads(prev.get("bundles_json") or "{}")
    curr_bundles: dict[str, str] = json.loads(curr.get("bundles_json") or "{}")

    new_bundles = sorted(k for k in curr_bundles if k not in prev_bundles)
    changed_bundles = sorted(
        k for k in curr_bundles if k in prev_bundles and curr_bundles[k] != prev_bundles[k]
    )
    removed_bundles = sorted(k for k in prev_bundles if k not in curr_bundles)

    return {
        "previous_snapshot_id": prev.get("id"),
        "previous_created_at": prev.get("created_at"),
        "current_snapshot_id": curr.get("id"),
        "current_created_at": curr.get("created_at"),
        "new_routes": sorted(curr_routes - prev_routes),
        "removed_routes": sorted(prev_routes - curr_routes),
        "new_params": sorted(curr_params - prev_params),
        "new_bundles": new_bundles,
        "changed_bundles": changed_bundles,
        "removed_bundles": removed_bundles,
        "has_changes": bool(
            (curr_routes - prev_routes)
            or (curr_params - prev_params)
            or new_bundles
            or changed_bundles
        ),
    }


def save_surface_snapshot(
    target: str,
    *,
    host: str = "",
    routes: list[str] | None = None,
    bundles: dict[str, str] | None = None,
    params: list[str] | None = None,
    label: str = "",
) -> dict[str, Any]:
    """Store a JS bundle & API route snapshot and diff against the prior snapshot."""
    norm_target = normalize_target_key(target)
    norm_host = (clean_optional(host) or "").strip().lower()[:255]
    norm_label = (clean_optional(label) or "").strip()[:120]
    norm_routes = _norm_list(routes)
    norm_params = _norm_list(params)
    norm_bundles = _norm_bundles(bundles)
    now = datetime.now(UTC).isoformat()
    snap_id = f"snap_{secrets.token_hex(6)}"

    with _SNAP_LOCK, connect_db(db_path_for(target)) as conn:
        _ensure_snapshots_table(conn)
        prev_row = conn.execute(
            """
            SELECT * FROM surface_snapshots
            WHERE target = ? AND host = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (norm_target, norm_host),
        ).fetchone()
        conn.execute(
            """
            INSERT INTO surface_snapshots (
                id, target, host, label, bundles_json, routes_json, params_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snap_id,
                norm_target,
                norm_host,
                norm_label,
                json.dumps(norm_bundles),
                json.dumps(norm_routes),
                json.dumps(norm_params),
                now,
            ),
        )
        curr_row = conn.execute(
            "SELECT * FROM surface_snapshots WHERE id = ?",
            (snap_id,),
        ).fetchone()
        curr = dict(curr_row) if curr_row else {}
        result: dict[str, Any] = {
            "success": True,
            "snapshot_id": snap_id,
            "target": norm_target,
            "host": norm_host,
            "route_count": len(norm_routes),
            "param_count": len(norm_params),
            "bundle_count": len(norm_bundles),
        }
        if prev_row is not None:
            result["diff_vs_previous"] = _compute_diff(dict(prev_row), curr)
        return result


def compute_surface_diff(target: str, *, host: str = "") -> dict[str, Any]:
    """Compare the latest two snapshots for ``(target, host)``."""
    db_path = db_path_for(target)
    norm_target = normalize_target_key(target)
    norm_host = (clean_optional(host) or "").strip().lower()[:255]
    if not db_path.exists():
        return {"success": True, "target": norm_target, "host": norm_host, "comparable": False}

    with _SNAP_LOCK, connect_db(db_path) as conn:
        _ensure_snapshots_table(conn)
        rows = conn.execute(
            """
            SELECT * FROM surface_snapshots
            WHERE target = ? AND host = ?
            ORDER BY created_at DESC LIMIT 2
            """,
            (norm_target, norm_host),
        ).fetchall()
        if len(rows) < 2:
            return {
                "success": True,
                "target": norm_target,
                "host": norm_host,
                "comparable": False,
                "snapshot_count": len(rows),
            }
        diff = _compute_diff(dict(rows[1]), dict(rows[0]))
        return {
            "success": True,
            "target": norm_target,
            "host": norm_host,
            "comparable": True,
            **diff,
        }


@function_tool(strict_mode=False)
def snapshot_api_surface(
    ctx: RunContextWrapper,
    target: str,
    host: str = "",
    routes: list[str] | None = None,
    bundles: dict[str, str] | None = None,
    params: list[str] | None = None,
    label: str = "",
) -> dict[str, Any]:
    """Save extracted API routes, parameters, and JS bundle hashes for diffing across runs.

    Automatically returns ``diff_vs_previous`` when a prior snapshot exists for
    the same ``(target, host)`` so you can prioritize newly shipped endpoints.
    """
    _ = ctx
    return save_surface_snapshot(
        target,
        host=host,
        routes=routes,
        bundles=bundles,
        params=params,
        label=label,
    )


@function_tool
def diff_api_surface(
    ctx: RunContextWrapper,
    target: str,
    host: str = "",
) -> dict[str, Any]:
    """Return added/removed routes, params, and changed JS bundles since the prior snapshot."""
    _ = ctx
    return compute_surface_diff(target, host=host)
