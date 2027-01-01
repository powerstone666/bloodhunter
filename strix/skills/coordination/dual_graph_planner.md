---
name: dual_graph_planner
description: "Planner -> Worker -> Intent orchestration backed by the persistent dual-graph (asset + exploration) and Dreamer consolidation."
---

# Dual-Graph Planner & Worker Coordination

Use this coordination pattern so the Root Agent acts as a **Planner** and each Subagent executes a single focused **Intent** backed by the persistent per-target dual-graph.

## 1. Root Agent (Planner) Loop

1. **Seed from persisted graph**: at the start of a scan, call `get_target_graph(target)` (or `query_target_knowledge`) to see prior endpoints, technologies, auth roles, open hypotheses, and attack chains.
2. **Dispatch one Intent per Subagent**: spawn focused subagents (`create_agent`) for specific `open` surfaces or attack chains rather than broad monolithic tasks.
3. **Consolidate between waves**: after subagents finish (`wait_for_agents`), call `run_dreamer_consolidation(target)` to parameterize repeated endpoints, clean orphan edges, and synthesize new multi-step `attack_chains` (`ssrf_to_internal_pivot`, `lfi_to_secret_or_rce`, `ai_surface_oob_chain`, `capability_bridge`, `multi_role_idor`).
4. **Pivot & Gate**: inspect `directives` and `can_finish` from `run_dreamer_consolidation`. Do not call `finish_scan` while `can_finish` is `false` or unlocked `open` chains remain; if 3 repeated attempts on a surface yield zero new facts, pivot to a different attack surface or chain.

## 2. Subagent (Worker) Contract

- Query only the relevant slice of `query_target_knowledge(target, ...)` before starting.
- Record discovered endpoints, roles, controls, and hypotheses with `record_target_fact(..., status="observed"|"open"|"verified"|"ruled_out")`.
- Link relationships with `link_target_facts` (e.g. `requires`, `protected_by`, `enables`) and multi-step chains with `record_attack_chain`.
- Finish cleanly with `agent_finish` so the Planner can consolidate and pivot.
