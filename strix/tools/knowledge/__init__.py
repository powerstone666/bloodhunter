"""Persistent per-target cross-run dual-graph knowledge store and Dreamer consolidation."""

from strix.tools.knowledge.correlation import (
    build_app_relationship_map,
    get_app_relationship_map,
    link_app_relation,
    record_app_relation,
)
from strix.tools.knowledge.dreamer import consolidate_target_graph, run_dreamer_consolidation
from strix.tools.knowledge.perception import (
    compute_blindspots_and_chains,
    find_capability_chains,
    query_tool_catalog,
    search_tool_catalog,
)
from strix.tools.knowledge.primitives import (
    fetch_primitives,
    list_primitives,
    record_primitive,
    save_primitive,
)
from strix.tools.knowledge.snapshots import (
    compute_surface_diff,
    diff_api_surface,
    save_surface_snapshot,
    snapshot_api_surface,
)
from strix.tools.knowledge.standards import lookup_standard, search_standards
from strix.tools.knowledge.store import (
    delete_target_fact,
    get_target_graph,
    link_target_facts,
    query_target_knowledge,
    record_attack_chain,
    record_target_fact,
)
from strix.tools.knowledge.subdomains import (
    get_subdomain_tracker,
    track_subdomains,
    update_subdomain_status,
)


__all__ = [
    "build_app_relationship_map",
    "compute_blindspots_and_chains",
    "compute_surface_diff",
    "consolidate_target_graph",
    "delete_target_fact",
    "diff_api_surface",
    "fetch_primitives",
    "find_capability_chains",
    "get_app_relationship_map",
    "get_subdomain_tracker",
    "get_target_graph",
    "link_app_relation",
    "link_target_facts",
    "list_primitives",
    "lookup_standard",
    "query_target_knowledge",
    "query_tool_catalog",
    "record_app_relation",
    "record_attack_chain",
    "record_primitive",
    "record_target_fact",
    "run_dreamer_consolidation",
    "save_primitive",
    "save_surface_snapshot",
    "search_standards",
    "search_tool_catalog",
    "snapshot_api_surface",
    "track_subdomains",
    "update_subdomain_status",
]
