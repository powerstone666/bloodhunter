<div align="center">

# BloodHunter

### Autonomous AI Penetration Testing & Security Validation Platform (Red-Team Edition)

<br/>

<a href="https://github.com/powerstone666/bloodhunter"><img src="https://img.shields.io/badge/BloodHunter-powerstone666%2Fbloodhunter-dc2626?style=for-the-badge&logo=github&logoColor=white" alt="BloodHunter Repo"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache%202.0-ef4444?style=for-the-badge" alt="License"></a>

</div>

> [!IMPORTANT]
> **Fork & Attribution Disclaimer:** **BloodHunter** is a customized and upgraded fork of the open-source **[Strix](https://github.com/usestrix/strix)** project (`https://github.com/usestrix/strix`), built under the Apache 2.0 License with extended orchestration, cost/cache optimizations, custom offensive security skills, and a red-themed TUI & Web Viewer.

---

## Overview

**BloodHunter** is an autonomous multi-agent AI penetration testing platform that dynamically runs, probes, and validates real vulnerabilities with reproducible proofs-of-concept inside an isolated Docker sandbox.

### Core Pentesting Capabilities

- **Agentic Pentesting Toolkit:**
  - **HTTP Interception Proxy (Caido):** Full request/response inspection, replay, and traffic manipulation with `caido-cli --no-sync` — proxies all sandbox traffic by default, except the bulk scanners `ffuf`, `nuclei`, `httpx` and `katana`, which run direct so they don't choke the single Caido process (`STRIX_PROXY_ALL=1` or an upstream proxy routes those through it too)
  - **Browser Exploitation (`agent-browser` 0.45.1 via CDP):** Fast headless Chromium automation with compact `@eN` accessibility-tree snapshots, `AGENT_BROWSER_CONTENT_BOUNDARIES=1` (marks untrusted page content to guard against prompt injection), `--observe` for one-call act-and-read-the-delta, `read` / `--outline` / `--filter`, `screenshot --if-changed`, `--restore [name]` session persistence, text-only model handling, and **WebMCP tool discovery/invocation**
  - **Expanded Docker Sandbox Arsenal** (`containers/Dockerfile`; a faster incremental `containers/Dockerfile.local` is also included without `netexec`, `chisel`, or the `agent-browser` 0.45.1 upgrade):
    - *Recon & DNS:* `gau`, `alterx`, `dnsx`, plus background `nuclei` template updates on startup (`STRIX_SKIP_NUCLEI_UPDATE=1` to skip)
    - *Web, API & Realtime:* `dalfox`, `grpcurl`, `wscat`
    - *Supply Chain & SCA:* `osv-scanner`, `syft`, `grype`, `pip-audit`
    - *Cloud, K8s & Internal/AD:* `awscli`, `cloudfox`, `kubectl`, `impacket`, `netexec`, `chisel`
    - *AI, MCP & Mobile:* `mcp`, `@modelcontextprotocol/inspector`, `promptfoo`, `android-tools-adb`
  - **Shell & Python Exploit Runtime:** Interactive Kali/sandbox terminal and custom Python PoC execution
  - **SAST + DAST & API Contract Testing:** Source-aware code analysis, OpenAPI/Swagger/Postman spec testing, and PR diff-scoped scans
  - **Multi-Agent Graph Orchestration:** Specialized agents for recon, exploitation, verification, and remediation with structured CVSS/OWASP reporting and auto-patch generation
  - **MCP Server Integration & Headless CI/CD:** Connect custom MCP servers (`~/.strix/mcp-servers.json`), run headless (`-n`) in CI/CD, or sign in via ChatGPT subscription (`bloodhunter auth login chatgpt`)
- **OWASP Top 10 & Beyond:** Broken Access Control (IDOR, BFLA, privilege escalation), SQLi/NoSQLi/SSTI/RCE, SSRF/XXE/deserialization, XSS/prototype pollution/CSRF, business logic & race conditions, JWT/auth bypasses, and cloud/infrastructure misconfigurations

### Upgraded Capabilities in BloodHunter

- **Token, Cost & Cache Efficiency (Optimized for Local & Cloud Models):**
  - **`--litemode` (`BLOODHUNTER_LITE_MODE`) for local models** (Ollama, LM Studio, llama.cpp): short system prompt, **26 built-in tools (+ 4 MCP tools)** with trimmed schemas, **on-demand single-skill loading** (only matching sections of long skills), and sequential **1-by-1 subagent execution** for local KV-cache limits (auto-enables when context window is ≤ 64K tokens, reads loaded context length from LM Studio, enforces a **12K minimum** window, and uses a **40K local fallback** for loopback hosts)
  - **`~98.6%` observed prompt cache hit rate:** prefix-stable sticky prompt caching (`<cache_point>` + OpenRouter sticky sessions), skill paging (keeps 1 in lite mode, 2 when prompt caching is disabled), and section-based retrieval (dropping a full multi-portal run from ~\$100 / 250M tokens to **\$28.71 / 97.6M tokens**)
  - **Map-reduce compaction** preserving discovered subdomains, active sessions/tokens, and pinned facts; **80K soft compaction cap**, tighter tool-output bounds (`4,000` tokens / `400` lines), `max_context_images=2`, `summary_max_tokens=3,000`, `create_agent` default **`inherit_context=False`**, and **medium default reasoning effort** (`BLOODHUNTER_REASONING_EFFORT`) with `effort=1` for mechanical recon/crawling and highest `effort` for complex logic/exploit chains
  - **`--rate N`** LLM RPM rate limiter (`BLOODHUNTER_RATE_LIMIT_RPM` / `STRIX_RATE_LIMIT_RPM`), **`--max-turns 0` / `--unlimited-turns`** (now default unlimited), **`--user-agent <UA>`**, auto-expanding `.txt`/`.list` files passed to `--target`, and automatic **multi-key API rotation** (`LLM_API_KEYS`) on `429`/rate limits
- **On-Demand Skill Loading & Recommendation Engine:**
  - Preloaded routing table (`skill_router`) in the root agent's cached prompt plus `recommend_skills` tool mapping target signals (Web, Android, AI/MCP, Cloud, OT, etc.) to primary skills, companion skills, and exact tools/MCPs—with **on-demand paged loading** (`load_skill`), automatic companion hints, and reminders when spawning subagents without skills
- **Runtime Guardrails & Zero-Impact Report Gate:**
  - Hard **`C:N/I:N/A:N` rejection gate** in `create_vulnerability_report` so informational/no-impact observations cannot be filed as vulnerabilities—applied **by principle** (not just a closed checklist), including banning standalone user/account enumeration, bare missing headers, open ports/versions without proof, weak password notes, self-XSS, and public client keys
  - Deterministic **loop guard** (blocks repeated identical tool calls: max 3 in a 24-call window, with exempt polling/read tools), **content-filter recovery** (`redact_recent_tool_outputs`), self-correcting **failure & signal hints** (Caido proxy error pages, WAF/Cloudflare blocks, CAPTCHAs, timeouts, `identity_diff` / `replay_tamper_suite` hits), **smart validation errors** (required-field skeletons + CVSS enum guide), strict subagent scope directives, escalate-on-block handoffs, and pinned assigned tasks
  - **4-variant runnable PoCs** required in vulnerability reports (`curl`, Python, TypeScript, and complete Node.js script), structured **CVE root-cause triage** (NVD/OSV/`vulnx`/`patch_diff`), mandatory **read-only post-SSRF depth checklist**, and **PII hunting with Public-vs-Private verification**
- **Multi-Agent Coordination, Dual-Graph Planning & Cross-App Mapping:**
  - **Live finding broadcasts** so every running agent sees newly confirmed vulnerabilities and avoids duplicate work; strict disjoint `(surface, vuln_class)` ownership and checking `blocked:<surface>` before spawning
  - **App Relationship Mapper** (`effort=1`, `inherit_context=False`) auto-infers shared ties and scores weak-link pivots across 2+ subdomains/apps via `link_app_relation` / `get_app_relationship_map`
  - **Wave-Checkpoint Strategy Analyst** (`effort=1`, `inherit_context=False`) reviews graph/notes/reports/agent-graph between waves to return top pivots and workers to steer/stop; **`view_agent_graph`** shows turns, findings, and live cost per worker
  - **Dual-Graph Planner & Dreamer consolidation** (`run_dreamer_consolidation`: orphan-edge cleanup, `{id}`/`{uuid}` endpoint parameterization, deterministic attack-chain synthesis, and `can_finish` + `directives` gate)
- **Section-Based Retrieval & Context Trimming:**
  - Query-aware section retrieval for `get_threat_model` (stripping Mermaid diagrams by default), `get_note`, and `get_target_graph` so agents only pull the sections they need instead of dumping full documents into context
- **Persistent Target Memory, Subdomain Tracking & Cross-Run Threat Models:**
  - Per-target SQLite knowledge graph (`record_target_fact`, `query_target_knowledge`, `delete_target_fact`, `link_target_facts`, `record_attack_chain`, `get_target_graph`) with strict cross-target isolation, **cross-run threat model hydration** (freshness ranking + git-HEAD staleness check), **subdomain coverage tracking** (`track_subdomains`, `update_subdomain_status`, `get_subdomain_tracker`, optional `STRIX_TRACKER_DIR` markdown tracker), hardened `<run_dir>/artifacts` → `/workspace/.artifacts` bind mount for host `rea` MCP (rejects non-artifact host paths and traversal escapes), and opt-in **in-sandbox `rea`** (`BLOODHUNTER_REA_IN_SANDBOX=1`, running `docker exec -i <container_id> rea-agents mcp` with direct container paths)
- **Bug Bounty Program-URL Intake:**
  - When given a program URL (e.g., `hackerone.com/<program>`, `bugcrowd.com/...`, `intigriti.com/...`, `yeswehack.com/...`, `immunefi.com/...`), **never tests the platform itself**—reads the full program page first, persists in-scope/out-of-scope assets and rules, applies required custom headers/`User-Agent` via `add_rewrite_rule`, and tests only in-scope targets
- **Upgraded Offensive Tooling & Multi-Provider Research:**
  - Cross-role authorization diffing (`identity_diff`), header/method replay tampering (`replay_tamper_suite` with **8 built-in presets**), raw HTTP replay (`wiretools` via Caido), **in-sandbox synchronized racing** (`race_http` with pre-connected / last-byte barrier sync, fail-closed without a sandbox), proxy **HTTP rewrite rules** (`add_rewrite_rule` / `list_rewrite_rules` / `remove_rewrite_rule`), enhanced `repeat_request` overlays (`method`, `remove_params/headers/cookies`, `json_patch`, `strip_auth`, `actor`), disk-persisted **auth/JWT session tools** (`save_auth_session`, `get_auth_session`, `list_auth_sessions`, `clear_auth_session`, `inspect_auth_token` checking `alg: none`, `HS*`, `exp`, `kid`, `jku`/`x5u`), opt-in passive **HTTP + DNS OOB listener** (`allocate_oob_probe`, `poll_oob_interactions`, `list_oob_probes`), per-agent **`remember`/`recall`** (BM25 archival search) + **`recall_past_findings`** (searches prior scans), and `web_search` / `web_get_contents` with **Tavily (`/extract`) → Exa → Perplexity → DuckDuckGo (HTML + Lite)** fallback
- **Expanded Vulnerability & Tech Playbooks:**
  - *Recon, Pivoting & Post-SSRF:* Post-SSRF internal surface pivoting (`internal_surface_pivoting`), external & legacy asset recon (`external_recon`: Shodan, WPScan, third-party vendor & edge/OT triage), API recon (`api_recon`), post-exploitation (`post_exploitation`), adversarial simulation (`adversarial_simulation`), patch diffing (`patch_diff`), parallel quick-mode delegation, and bug bounty intake (`bug_bounty_methodology`)
  - *AI / Agentic & MLOps:* MCP, AI Gateways (Ollama/vLLM/TGI/Triton/LocalAI/Gemini `AIza...`), **MLOps pipelines** (`mlops_pipeline_security`: MLflow, Ray, Gradio, Streamlit, Jupyter, ComfyUI, unsafe `.pkl`/`torch.load`/Keras `.h5`), RAG/vector DBs, memory poisoning, reasoning-trace extraction, conversational IDOR/ATO, embedded ML, AI-to-Web sink routing, and **WebMCP**
  - *Web, Mobile & Reverse Engineering:* Android APK/device testing (`android_surface`, `android_device`), **REA** reverse engineering (`rea`: ELF/PE/Mach-O, APKs/IPAs/HAP/ZIP/JAR, WASM, Electron ASAR, obfuscated JS; never call `describe_mcp("rea")` on its 285-tool catalog), web cache poisoning (`web_cache_poisoning`), password reset (`password_reset`), auth/login flows (`auth_login_testing`: reuse-before-login, `mail.tm`, OTP), business logic (beneficiary cooling-off bypass, bulk export / steal-and-leak), Firebase/client-key scope validation, homoglyph attacks (`homoglyph`), and third-party code review (`third_party_code_review`: mandatory `sha256sum` + blocklist + source audit before executing downloaded PoCs)
  - *Stacks, Protocols & Supply Chain:* Web3/Solidity, Shopify, WordPress, PHP, JSON-RPC, Message Brokers & OT/ICS (`ActiveMQ`, `RabbitMQ`, `Kafka Connect`/`Schema Registry`, `MQTT`, `Modbus`/`BACnet`, `OPC-UA`, `Niagara Fox` read-only), and Supply-Chain tampering (`.pth`/`sitecustomize`/`setup.py` `cmdclass`, npm `preinstall`/`postinstall`, CI/CD `pull_request_target` / unpinned Actions / `curl | bash`)
- **Resilience Against AI & Sandbox Traps:**
  - Built-in safeguards against zip/tar/memory bombs, oversized response/JSON/DOM payloads, hidden prompt-injection / context-bombing traps, and malicious install-hooks or honeytokens in untrusted target repositories

### Rebuilt Web Observability Console (`bloodhunter view`)

Rebuilt from scratch in a dark/crimson Material Design 3-inspired interface focused on clean, read-only observability without clutter or paid cloud upsells:

- **Overview Dashboard:** KPI summary strip, interactive **Token & Cache Hit Donut** (SVG), **Tool Matrix**, **Per-Agent Cost & Token Bars**, **Live Activity Feed**, header **Run Switcher**, and copyable **CLI rerun card**
- **Interactive Knowledge Graph (`#graph=<run>`):** Full-page `d3-force` graph (`/api/graph`, up to 900 nodes) combining the current run (findings, tested surfaces, agents) with the persistent cross-run SQLite knowledge store, featuring pan/zoom, liveness filters (`Active now`, `Not checked`, `Dead or stopped`), connections list, and an inline slide-under Agent Trace panel
- **Findings View:** Live search (title/target/endpoint/CVE), severity filtering, full CVSS/4-variant PoC/evidence breakdown, and clean report inspection
- **Agents & Standalone Trace View (`#agent=<id>:<run>`):** Hierarchical multi-agent execution tree with status, turn counts, findings filed, and live cost per worker, plus a standalone transcript/trace tab with auto-scroll, approval history, and live steering composer
- **Coverage View (`/api/coverage`):** Per-subdomain/host coverage grouped by state with filter, search, and progress bar
- **Tools View:** Paginated **Tool calls** frequency bars and **Skills loaded** (aggregating preloaded skills and `load_skill` events with agent counts)
- **Standalone Live Browser Handoff (`/live-browser`):** Backend-served CDP handoff page (`/api/browser/frame`, `/api/browser/input`) with 800ms PNG polling and click/type/key/scroll/`goto` controls to solve CAPTCHAs, 2FA, or SSO logins manually and hand the session back to the agent
- **Report, History & Theme:** Rendered final report preview, paginated browsable past runs (**unlocked locally via session capability — no email verification gate**), Markdown/JSON download, browser print-to-PDF (`window.print()`), and configurable dark/light theme support

---

## Quick Start

**Prerequisites:**
- Docker (running)
- Python 3.12+ with `uv`
- An LLM API key (OpenAI, Anthropic, Google, OpenRouter, DeepSeek, or a local LM Studio / Ollama server)

### Installation & First Scan

```bash
git clone https://github.com/powerstone666/bloodhunter.git
cd bloodhunter
uv sync

# Configure your AI provider
export BLOODHUNTER_LLM="openrouter/z-ai/glm-5.3"
export LLM_API_KEY="your-api-key"

# Optional: web search keys (auto-falls back Tavily -> Exa -> Perplexity -> DDG)
export TAVILY_API_KEY="your-tavily-key"

# Run a scan
uv run bloodhunter --target ./app-directory
```

> [!NOTE]
> Results and run artifacts are saved to `bloodhunter_runs/<run-name>`.

### Local Web Console

```bash
# Open the most recent run
uv run bloodhunter view

# Open a specific run
uv run bloodhunter view my-run-name
```

---

## Usage Examples

```bash
# Web application pentest
uv run bloodhunter --target https://example.com

# Local model / low-KV-cache mode (1-by-1 subagent execution)
uv run bloodhunter --target https://example.com --litemode

# Rate-limited API calls (e.g., max 20 LLM requests/min)
uv run bloodhunter --target https://example.com --rate 20

# Custom bug-bounty User-Agent & unlimited turns (default)
uv run bloodhunter --target https://example.com --user-agent "MyBountyHandle/1.0" --unlimited-turns

# Headless CI/CD scan with budget cap
uv run bloodhunter -n --target ./ --scan-mode quick --max-budget 10

# Resume a previous run
uv run bloodhunter --resume <run-name>
```

---

## Acknowledgements

BloodHunter is built on the open-source **[Strix](https://github.com/usestrix/strix)** architecture and powered by [LiteLLM](https://github.com/BerriAI/litellm), [Caido](https://github.com/caido/caido), [Nuclei](https://github.com/projectdiscovery/nuclei), [Playwright](https://github.com/microsoft/playwright), and [Bubble Tea](https://github.com/charmbracelet/bubbletea).

> [!WARNING]
> **Authorized use only.** BloodHunter actively tests the targets you point it at. Only run it against systems you own or have **explicit, written permission** to test, and stay within the agreed scope. You alone are responsible for obtaining authorization and complying with applicable laws. BloodHunter is provided "as is" with no warranty or liability for misuse.
