"""Endpoint inventory: what the proxy saw, against what coverage accounts for.

The coverage ledger only holds what agents chose to write down, so an endpoint
nobody looked at leaves no trace in it. The inventory is built from captured
traffic instead, which makes that omission visible.

A ledger row counts for an endpoint when its surface names the same path (and
the same method and host, where it names them). A row that cannot be matched
leaves the endpoint listed as untested: over-reporting a gap is recoverable,
claiming coverage that did not happen is not.
"""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING, Any

from strix.report.writer import atomic_write_text


if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path


logger = logging.getLogger(__name__)

INVENTORY_FILENAME = "endpoints.json"

_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})
_STATIC_SUFFIXES = (
    ".css",
    ".gif",
    ".ico",
    ".jpeg",
    ".jpg",
    ".js",
    ".map",
    ".png",
    ".svg",
    ".ttf",
    ".webp",
    ".woff",
    ".woff2",
)
_ID_SEGMENT = re.compile(
    r"\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{16,}"
    r"|\{[^}]*\}|<[^>]*>|:\w+",
    re.IGNORECASE,
)
# A URL, a bare path, or ``host.tld/path``, each starting a word.
_SURFACE_PATH = re.compile(
    r"(?<!\S)(?:https?://(?P<url_host>[^/\s]+)(?P<url_path>/\S*)?"
    r"|(?P<host>[\w.-]+\.[a-z]{2,}(?::\d+)?)(?P<host_path>/\S*)"
    r"|(?P<path>/\S*))",
    re.IGNORECASE,
)


def normalize_path(path: str) -> str:
    """Collapse identifiers so one route is one endpoint."""
    segments = [
        "{id}" if _ID_SEGMENT.fullmatch(segment) else segment
        for segment in path.split("?", 1)[0].split("#", 1)[0].split("/")
        if segment
    ]
    return "/" + "/".join(segments)


def endpoint_from_request(
    method: str, host: str, port: int, path: str, *, is_tls: bool
) -> dict[str, str] | None:
    """The inventory row for one captured request, or ``None`` if it is not a route."""
    method = method.upper()
    if method not in _METHODS or path.split("?", 1)[0].lower().endswith(_STATIC_SUFFIXES):
        return None
    host = host.lower()
    if port != (443 if is_tls else 80):
        host = f"{host}:{port}"
    return {"method": method, "host": host, "path": normalize_path(path)}


def load_inventory(state_dir: Path) -> list[dict[str, str]]:
    path = state_dir / INVENTORY_FILENAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        logger.warning("endpoint inventory at %s is unreadable", path, exc_info=True)
        return []
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def merge_inventory(state_dir: Path, rows: Iterable[dict[str, str]]) -> list[dict[str, str]]:
    """Add ``rows`` to the saved inventory. Resumed runs keep what they saw before."""
    merged = {
        (row["host"], row["path"], row["method"]): row
        for row in [*load_inventory(state_dir), *rows]
    }
    inventory = [merged[key] for key in sorted(merged)]
    atomic_write_text(state_dir / INVENTORY_FILENAME, json.dumps(inventory))
    return inventory


def _surface_claims(surface: str) -> list[tuple[str, str, str]]:
    """``(method, host, path)`` named by a ledger surface; blank means unstated."""
    words = surface.replace("`", " ").replace('"', " ").replace("'", " ").split()
    method = next((w.upper() for w in words if w.upper() in _METHODS), "")
    claims = []
    for match in _SURFACE_PATH.finditer(" ".join(words)):
        host = match["url_host"] or match["host"] or ""
        path = match["url_path"] or match["host_path"] or match["path"] or "/"
        claims.append((method, host.lower(), normalize_path(path.rstrip(".,;:)"))))
    return claims


def endpoint_coverage(
    inventory: list[dict[str, str]], entries: list[dict[str, Any]]
) -> dict[str, Any]:
    """Split the inventory into tested, open (follow-up only) and untested."""
    hosts: dict[tuple[str, str], set[str]] = {}
    for row in inventory:
        hosts.setdefault((row["method"], row["path"]), set()).add(row["host"])

    claims = [
        (claim, str(entry.get("outcome", "")))
        for entry in entries
        for claim in _surface_claims(str(entry.get("surface", "")))
    ]
    result: dict[str, list[str]] = {"tested": [], "open": [], "untested": []}
    for row in inventory:
        # A surface without a host only counts when one host has that route.
        unambiguous = len(hosts[(row["method"], row["path"])]) == 1
        outcomes = {
            outcome
            for (method, host, path), outcome in claims
            if path == row["path"]
            and method in ("", row["method"])
            and (host == row["host"] if host else unambiguous)
        }
        bucket = "untested" if not outcomes else "tested"
        if outcomes == {"needs_follow_up"}:
            bucket = "open"
        result[bucket].append(f"{row['method']} {row['host']}{row['path']}")
    return {"total": len(inventory), **result}
