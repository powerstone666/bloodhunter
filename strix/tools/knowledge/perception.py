"""Runtime perception helpers: blindspot detection, capability chains, and tool catalog search."""

from __future__ import annotations

from typing import Any

from agents import RunContextWrapper, function_tool

from strix.tools.knowledge.primitives import fetch_primitives
from strix.tools.knowledge.store import connect_db, db_path_for, normalize_target_key


# Curated compact catalog index for deterministic tool RAG lookups.
_TOOL_CATALOG: tuple[tuple[str, str, str], ...] = (
    (
        "recommend_skills",
        "skills",
        "Recommend primary skills, companions, and tools/MCPs for a target signal.",
    ),
    ("load_skill", "skills", "Load full or paged skill playbooks on demand."),
    ("lookup_standard", "knowledge", "Offline search across OWASP WSTG, MITRE ATT&CK, and CWE."),
    ("record_primitive", "knowledge", "Save a non-reportable low-impact quirk for later chaining."),
    ("list_primitives", "knowledge", "List saved primitives and suggested chain_candidates."),
    (
        "find_capability_chains",
        "knowledge",
        "Report untested blindspots (hosts/endpoints) and chain candidates.",
    ),
    (
        "snapshot_api_surface",
        "knowledge",
        "Save JS bundle hashes, routes, and params and diff against prior run.",
    ),
    (
        "diff_api_surface",
        "knowledge",
        "Show newly added/removed routes, params, and changed JS bundles.",
    ),
    (
        "link_app_relation",
        "knowledge",
        "Connect two subdomains/apps via shared backend, IP, auth issuer, or key.",
    ),
    (
        "get_app_relationship_map",
        "knowledge",
        "Return cross-app link board and ranked weak_link_pivots.",
    ),
    (
        "run_dreamer_consolidation",
        "knowledge",
        "Parameterize endpoints, synthesize attack chains, and check can_finish.",
    ),
    ("track_subdomains", "recon", "Persist discovered subdomains across compaction and resumes."),
    (
        "update_subdomain_status",
        "recon",
        "Mark subdomain status (untested, in_progress, tested, blocked).",
    ),
    ("get_subdomain_tracker", "recon", "Retrieve full tracked subdomain inventory and statuses."),
    ("save_auth_session", "auth", "Persist named cookies/Bearer headers for role-based reuse."),
    (
        "inspect_auth_token",
        "auth",
        "Decode JWT claims and flag alg:none, HS*, missing exp, kid, jku/x5u.",
    ),
    (
        "identity_diff",
        "proxy",
        "Replay an endpoint across identities/roles to detect IDOR/BOLA/BFLA.",
    ),
    (
        "replay_tamper_suite",
        "proxy",
        (
            "Replay with 8 presets: missing_auth, missing_csrf, host_spoof, infra_headers, "
            "method_override, verb_tamper, content_type, password_reset."
        ),
    ),
    (
        "repeat_request",
        "proxy",
        "Replay a captured Caido request with method/header/cookie/json_patch/actor overlays.",
    ),
    (
        "add_rewrite_rule",
        "proxy",
        "Inject custom headers (e.g. bug bounty User-Agent) across proxied requests.",
    ),
    (
        "allocate_oob_probe",
        "oob",
        "Create a passive HTTP+DNS out-of-band canary for SSRF/blind bugs.",
    ),
    ("poll_oob_interactions", "oob", "Check whether any OOB probe received DNS/HTTP callbacks."),
    ("remember", "memory", "Save an agent-local durable fact/lead across compaction."),
    ("recall", "memory", "BM25 search over compacted agent history and saved notes."),
    (
        "recall_past_findings",
        "memory",
        "Search prior scans' vulnerabilities.json for historical findings.",
    ),
    ("web_search", "research", "Web search with Tavily -> Exa -> Perplexity -> DDG fallback."),
    ("web_get_contents", "research", "Fetch/extract full text of web pages or advisories."),
    ("list_mcps", "mcp", "List connected MCP servers (e.g. rea for binaries/APKs/ASAR/WASM/JS)."),
    (
        "search_mcp_tools",
        "mcp",
        "Search tools on a specific MCP connection without dumping full catalog.",
    ),
    (
        "create_vulnerability_report",
        "reporting",
        "File a verified finding (requires real C/I/A impact and 4-variant PoC).",
    ),
)


def compute_blindspots_and_chains(target: str) -> dict[str, Any]:
    """Identify untested assets/endpoints and open capability-chain candidates."""
    norm_target = normalize_target_key(target)
    db_path = db_path_for(target)
    if not db_path.exists():
        return {
            "success": True,
            "target": norm_target,
            "untested_subdomains": [],
            "open_endpoints": [],
            "chain_candidates": [],
        }

    untested_subdomains: list[str] = []
    open_endpoints: list[str] = []
    with connect_db(db_path) as conn:
        try:
            sub_rows = conn.execute(
                "SELECT subdomain FROM subdomains "
                "WHERE target = ? AND status IN ('discovered', 'untested', 'open') LIMIT 30",
                (norm_target,),
            ).fetchall()
            untested_subdomains = [str(r["subdomain"]) for r in sub_rows]
        except Exception:  # noqa: BLE001 - table may not exist yet on fresh targets
            untested_subdomains = []

        ep_rows = conn.execute(
            "SELECT subject FROM facts WHERE target = ? AND category = 'endpoint' "
            "AND status IN ('observed', 'open') LIMIT 30",
            (norm_target,),
        ).fetchall()
        open_endpoints = [str(r["subject"]) for r in ep_rows]

    prim_res = fetch_primitives(target, status="open", limit=30)
    return {
        "success": True,
        "target": norm_target,
        "untested_subdomains": untested_subdomains,
        "open_endpoints": open_endpoints,
        "primitive_count": prim_res.get("count", 0),
        "chain_candidates": prim_res.get("chain_candidates", []),
    }


def query_tool_catalog(query: str, *, limit: int = 8) -> dict[str, Any]:
    """Keyword search over BloodHunter's tool catalog (lightweight tool RAG)."""
    q = (query or "").strip().lower()
    if not q:
        return {"success": False, "error": "query is required", "tools": []}
    tokens = [t for t in q.replace("_", " ").split() if t]
    scored: list[tuple[int, dict[str, str]]] = []
    for name, category, desc in _TOOL_CATALOG:
        hay = f"{name.lower()} {category.lower()} {desc.lower()}"
        score = sum(5 if tok in name.lower() else 2 if tok in hay else 0 for tok in tokens)
        if score > 0:
            scored.append((score, {"name": name, "category": category, "description": desc}))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    bounded = max(1, min(int(limit or 8), 20))
    return {"success": True, "query": query, "tools": [item for _, item in scored[:bounded]]}


@function_tool
def find_capability_chains(ctx: RunContextWrapper, target: str) -> dict[str, Any]:
    """Find observation blindspots (untested hosts/endpoints) and primitive chain candidates."""
    _ = ctx
    return compute_blindspots_and_chains(target)


@function_tool
def search_tool_catalog(
    ctx: RunContextWrapper,
    query: str,
    limit: int = 8,
) -> dict[str, Any]:
    """Search BloodHunter tools by capability (e.g. ``"jwt"``, ``"diff api"``, ``"oob"``)."""
    _ = ctx
    return query_tool_catalog(query, limit=limit)
