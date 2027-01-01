"""Deterministic skill, tool, and MCP recommendation engine (zero LLM cost).

Maps target signals (technologies, endpoints, symptoms, dead-ends) to:
- ``load_first``: primary skills to load before probing
- ``also_pair_with``: companion skills ("bought milk -> suggest tea & sugar")
- ``tools_and_mcps``: concrete tools and MCP servers to reach for

Also provides ``format_companion_hint`` so ``load_skill`` automatically appends
concise co-recommendation tips right inside its tool result.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SkillRoute:
    """One scenario entry in the recommendation engine."""

    scenario: str
    triggers: tuple[str, ...]
    primary: tuple[str, ...]
    companions: tuple[str, ...]
    tools: tuple[str, ...]
    why: str


ROUTES: tuple[SkillRoute, ...] = (
    SkillRoute(
        scenario="Authentication, login, JWT & session security",
        triggers=(
            "login",
            "signin",
            "signup",
            "auth",
            "jwt",
            "session",
            "mfa",
            "totp",
            "sso",
            "cookie",
        ),
        primary=("auth_login_testing", "authentication_jwt"),
        companions=("oauth", "password_reset", "csrf", "idor"),
        tools=("agent-browser", "identity_diff", "replay_tamper_suite"),
        why="Verify auth flows end-to-end and test obtained tokens across roles and subdomains.",
    ),
    SkillRoute(
        scenario="WebMCP tools registered by a web page",
        triggers=("webmcp", "modelcontext", "registertool"),
        primary=("webmcp",),
        companions=("idor", "broken_function_level_authorization", "llm_prompt_injection"),
        tools=("agent-browser", "identity_diff"),
        why=(
            "Page-registered tools are entry points the UI may never exercise; "
            "test their authorization."
        ),
    ),
    SkillRoute(
        scenario="Password reset & account recovery",
        triggers=(
            "reset",
            "forgot",
            "recovery",
            "magic link",
            "otp",
            "verification code",
            "mail.tm",
        ),
        primary=("password_reset",),
        companions=("auth_login_testing", "race_conditions", "idor"),
        tools=("replay_tamper_suite", "allocate_oob_probe"),
        why="Check host-header poisoning, token leaks, array params, predictability, and reuse.",
    ),
    SkillRoute(
        scenario="OAuth, OIDC & Auth0 flows",
        triggers=("oauth", "oidc", "auth0", "pkce", "authorize", "callback", "redirect_uri"),
        primary=("oauth", "auth0"),
        companions=("open_redirect", "csrf", "authentication_jwt"),
        tools=("identity_diff", "agent-browser"),
        why="Test redirect_uri validation, state/nonce binding, and cross-client token confusion.",
    ),
    SkillRoute(
        scenario="OpenAPI / Swagger / Postman API contracts",
        triggers=("openapi", "swagger", "postman", "api spec", "rest api"),
        primary=("api_spec_testing",),
        companions=("api_recon", "idor", "broken_function_level_authorization", "rea"),
        tools=("identity_diff", "replay_tamper_suite"),
        why="Enumerate every declared operation and diff permissions across identities.",
    ),
    SkillRoute(
        scenario="GraphQL APIs",
        triggers=("graphql", "gql", "introspection", "mutation", "apollo"),
        primary=("graphql",),
        companions=("idor", "broken_function_level_authorization", "query_language_injection"),
        tools=("identity_diff", "replay_tamper_suite"),
        why="Check batching, alias DoS, nested field authz, and mutation BOLA.",
    ),
    SkillRoute(
        scenario="JSON-RPC / RPC services",
        triggers=("jsonrpc", "json-rpc", "rpc", "hjson"),
        primary=("json_rpc",),
        companions=("broken_function_level_authorization", "mass_assignment", "race_conditions"),
        tools=("replay_tamper_suite", "identity_diff"),
        why="Probe hidden methods, batching bypasses, and per-method authorization.",
    ),
    SkillRoute(
        scenario="Payments, banking, beneficiary, coupons & business logic",
        triggers=(
            "payment",
            "checkout",
            "cart",
            "coupon",
            "voucher",
            "refund",
            "credit",
            "wallet",
            "bank",
            "beneficiary",
            "transfer",
            "quota",
            "subscription",
        ),
        primary=("business_logic",),
        companions=("race_conditions", "idor", "mass_assignment"),
        tools=("replay_tamper_suite", "identity_diff"),
        why="Test cooling-off bypass, concurrency/double-spend, and state-machine invariants.",
    ),
    SkillRoute(
        scenario="Bulk export, backups & steal-and-leak surfaces",
        triggers=(
            "export",
            "backup",
            "dump",
            ".sql",
            ".env",
            "tfstate",
            "bucket",
            "s3",
            "gcs",
            "blob",
        ),
        primary=("information_disclosure",),
        companions=("external_recon", "aws", "gcp", "azure"),
        tools=("ffuf", "httpx", "web_search"),
        why="Identify exposed backups, snapshots, and unbounded export endpoints read-only.",
    ),
    SkillRoute(
        scenario="SQL / NoSQL injection",
        triggers=(
            "sql",
            "mysql",
            "postgres",
            "sqlite",
            "mssql",
            "oracle",
            "sqli",
            "nosql",
            "mongo",
        ),
        primary=("sql_injection",),
        companions=("nosql_injection", "sqlmap"),
        tools=("sqlmap",),
        why="Confirm a concrete injection signal manually before launching sqlmap.",
    ),
    SkillRoute(
        scenario="File uploads & path traversal / LFI",
        triggers=("upload", "multipart", "avatar", "pdf", "docx", "svg", "lfi", "rfi", "traversal"),
        primary=("insecure_file_uploads", "path_traversal_lfi_rfi"),
        companions=("xss", "xxe", "ssrf", "rce"),
        tools=("allocate_oob_probe", "replay_tamper_suite"),
        why="Test content-type/extension bypass, SVG XSS, XXE, and path traversal.",
    ),
    SkillRoute(
        scenario="SSRF & internal network pivoting",
        triggers=(
            "ssrf",
            "webhook",
            "url fetch",
            "preview",
            "metadata",
            "imds",
            "internal",
            "169.254",
        ),
        primary=("ssrf", "internal_surface_pivoting"),
        companions=("header_injection", "web_cache_poisoning"),
        tools=("allocate_oob_probe", "replay_tamper_suite"),
        why="Verify egress with OOB probes first, then check loopback and metadata read-only.",
    ),
    SkillRoute(
        scenario="Reverse proxy, cache poisoning & header tampering",
        triggers=(
            "cache",
            "cdn",
            "cloudflare",
            "fastly",
            "akamai",
            "waf",
            "nginx",
            "smuggl",
            "header",
        ),
        primary=("web_cache_poisoning", "header_injection"),
        companions=("http_request_smuggling", "internal_surface_pivoting"),
        tools=("replay_tamper_suite",),
        why="Use infra_headers and host_spoof presets to surface routing differentials.",
    ),
    SkillRoute(
        scenario="LLM, AI chat, prompt injection & conversational ATO",
        triggers=(
            "llm",
            "ai",
            "chatbot",
            "assistant",
            "prompt",
            "jailbreak",
            "reasoning",
            "memory",
        ),
        primary=("llm_applications", "llm_prompt_injection"),
        companions=("conversational_idor_ato", "ai_memory_poisoning", "reasoning_trace_extraction"),
        tools=("agent-browser", "identity_diff"),
        why="Test prompt injection, tool/IDOR abuse via chat, and memory/trace leakage.",
    ),
    SkillRoute(
        scenario="MCP servers & agentic tool ecosystems",
        triggers=("mcp", "sse", "streamable http", "tool poisoning", "agentic"),
        primary=("mcp_security", "agentic_system_security"),
        companions=("oauth", "ssrf", "path_traversal_lfi_rfi"),
        tools=("list_mcps", "search_mcp_tools"),
        why="Check MCP OAuth audience/DCR, unauth tool invocation, and URI traversal.",
    ),
    SkillRoute(
        scenario="AI gateways & local model serving",
        triggers=(
            "litellm",
            "ollama",
            "vllm",
            "tgi",
            "triton",
            "localai",
            "lm studio",
            "llama.cpp",
            "gemini",
        ),
        primary=("ai_gateway_serving",),
        companions=("ssrf", "llm_applications", "embedded_ml_security"),
        tools=("httpx", "allocate_oob_probe"),
        why="Check master/virtual key isolation, multimodal SSRF, and unauth model actions.",
    ),
    SkillRoute(
        scenario="RAG & vector databases",
        triggers=(
            "rag",
            "vector",
            "embedding",
            "qdrant",
            "chroma",
            "weaviate",
            "milvus",
            "opensearch",
        ),
        primary=("rag_vector_security",),
        companions=("llm_prompt_injection", "idor", "information_disclosure"),
        tools=("identity_diff", "replay_tamper_suite"),
        why="Test exposed collections, metadata filter bypass, and document poisoning.",
    ),
    SkillRoute(
        scenario="MLOps pipelines & artifact deserialization",
        triggers=("mlflow", "ray", "gradio", "streamlit", "jupyter", "comfyui", "pickle", "keras"),
        primary=("mlops_pipeline_security",),
        companions=("insecure_deserialization", "rce", "dependency_cve_scanning"),
        tools=("httpx", "nuclei"),
        why="Check unauth job/artifact APIs, unsafe model deserialization, and secret leaks.",
    ),
    SkillRoute(
        scenario="Embedded / non-LLM ML models",
        triggers=("onnx", "tflite", "coreml", "pytorch", "sklearn", "xgboost", "classifier"),
        primary=("embedded_ml_security",),
        companions=("insecure_deserialization", "mlops_pipeline_security", "rea"),
        tools=("rea", "python"),
        why="Inspect model extraction, confidence leakage, evasion, and unsafe loaders.",
    ),
    SkillRoute(
        scenario="Firebase backend",
        triggers=("firebase", "firestore", "rtdb", "firebaseapp", "cloudfunctions", "aiza"),
        primary=("firebase",),
        companions=(
            "auth_login_testing",
            "broken_function_level_authorization",
            "dependency_cve_scanning",
            "rea",
        ),
        tools=("web_search", "identity_diff"),
        why="Audit Firestore/RTDB/Storage rules, overly broad auth checks, and SDK CVEs.",
    ),
    SkillRoute(
        scenario="Supabase backend",
        triggers=("supabase", "postgrest", "rls", "edge function"),
        primary=("supabase",),
        companions=("auth_login_testing", "sql_injection", "idor"),
        tools=("identity_diff", "replay_tamper_suite"),
        why="Test Row Level Security policies, PostgREST filters, and leaked service keys.",
    ),
    SkillRoute(
        scenario="WordPress, WooCommerce & plugins/themes",
        triggers=("wordpress", "wp-json", "wp-admin", "woocommerce", "plugin", "theme", "xmlrpc"),
        primary=("wordpress",),
        companions=("php", "sql_injection", "insecure_file_uploads"),
        tools=("wpscan", "ffuf", "nuclei"),
        why="Focus on third-party plugins/themes, admin-ajax, and REST auth bypasses.",
    ),
    SkillRoute(
        scenario="Shopify storefronts, themes & apps",
        triggers=("shopify", "liquid", "myshopify", "shpat_", "app proxy"),
        primary=("shopify",),
        companions=("xss", "ssti", "idor", "race_conditions"),
        tools=("agent-browser", "replay_tamper_suite"),
        why="Check HMAC bypasses, leaked shpat_ tokens, Liquid XSS/SSTI, and app IDORs.",
    ),
    SkillRoute(
        scenario="PHP applications & Composer dependencies",
        triggers=("php", "laravel", "symfony", "composer", "wordpress"),
        primary=("php",),
        companions=(
            "path_traversal_lfi_rfi",
            "insecure_deserialization",
            "dependency_cve_scanning",
        ),
        tools=("osv-scanner", "opengrep"),
        why="Audit Composer CVEs, wrapper LFI/RFI, type juggling, and unsafe unserialize.",
    ),
    SkillRoute(
        scenario="Web3, dApps & smart contracts",
        triggers=(
            "web3",
            "solidity",
            "evm",
            "wallet",
            "metamask",
            "siwe",
            "erc20",
            "contract",
            "ethereum",
        ),
        primary=("web3_security",),
        companions=("authentication_jwt", "business_logic", "race_conditions"),
        tools=("web_search", "python"),
        why="Check SIWE auth, RPC exposure, signature replay, reentrancy, and access control.",
    ),
    SkillRoute(
        scenario="Message brokers, middleware & OT/ICS",
        triggers=(
            "activemq",
            "rabbitmq",
            "kafka",
            "mqtt",
            "jolokia",
            "openwire",
            "modbus",
            "bacnet",
            "opcua",
            "danfoss",
            "scada",
            "ics",
            "ot",
        ),
        primary=("message_brokers_ot",),
        companions=("internal_surface_pivoting", "grafana_prometheus", "insecure_deserialization"),
        tools=("naabu", "nmap", "web_search"),
        why="Fingerprint brokers/OT read-only first and check critical CVEs like CVE-2026-34197.",
    ),
    SkillRoute(
        scenario="Observability stacks (Grafana / Prometheus)",
        triggers=("grafana", "prometheus", "alertmanager", "metrics", "loki", "jaeger"),
        primary=("grafana_prometheus",),
        companions=("internal_surface_pivoting", "kubernetes", "ssrf"),
        tools=("httpx", "replay_tamper_suite"),
        why="Turn exposed metrics/dashboards into topology, version CVEs, and credential leads.",
    ),
    SkillRoute(
        scenario="Supply chain, lockfiles, malicious hooks & CI/CD",
        triggers=(
            "lockfile",
            "package.json",
            "requirements.txt",
            "pyproject",
            "dependency",
            "cve",
            "supply chain",
            "npm",
            "pypi",
            "github actions",
            "postinstall",
            ".pth",
        ),
        primary=("dependency_cve_scanning",),
        companions=("npx_confusion", "source_aware_sast", "third_party_code_review", "rea"),
        tools=("trivy", "osv-scanner", "opengrep"),
        why="Combine known-CVE scanning with malicious install-hook and CI workflow checks.",
    ),
    SkillRoute(
        scenario="Web app JS bundles, obfuscated scripts, WASM, Electron ASAR & Protobuf",
        triggers=(
            "bundle",
            "minified",
            "obfuscated",
            "webpack",
            "vite",
            "chunk",
            "sourcemap",
            "wasm",
            "webassembly",
            "asar",
            "electron",
            "protobuf",
        ),
        primary=("rea",),
        companions=("api_recon", "electron_desktop_apps", "information_disclosure"),
        tools=(
            "rea",
            "analyze_web_bundle",
            "analyze_javascript_application",
            "compare_static_and_observed_endpoints",
            "inspect_wasm_artifact",
        ),
        why=(
            "Deobfuscate bundles, extract hidden API routes/secrets, "
            "compare static vs. live endpoints, and inspect WASM/ASAR."
        ),
    ),
    SkillRoute(
        scenario="Android APK/AAB, DEX, native .so, JNI, ADB & Frida",
        triggers=("apk", "aab", "android", "dex", "smali", "jni", "adb", "frida", "logcat"),
        primary=("rea", "android_surface"),
        companions=("android_device", "api_recon", "information_disclosure"),
        tools=(
            "rea",
            "inspect_android_package",
            "decode_android_resources",
            "search_android_classes",
            "inspect_android_jni_bindings",
            "pull_adb_package",
        ),
        why=(
            "Inspect Android manifest, classes, resources, JNI/.so libs, "
            "and pull/observe packages via ADB."
        ),
    ),
    SkillRoute(
        scenario="iOS IPA, native binaries (ELF/PE/Mach-O), Go/Rust & firmware",
        triggers=(
            "ipa",
            "ios",
            "mach-o",
            "objc",
            "swift",
            "plist",
            "binary",
            "elf",
            "pe ",
            "decompile",
            "reverse",
            "firmware",
            "pyinstaller",
        ),
        primary=("rea",),
        companions=("dependency_cve_scanning", "information_disclosure"),
        tools=("rea", "open_binary", "inspect_artifact", "search_strings"),
        why=(
            "Analyze native binaries, iOS bundles, and packaged executables "
            "via rea MCP instead of raw strings/grep."
        ),
    ),
    SkillRoute(
        scenario="Subdomains, legacy hosts & external recon",
        triggers=(
            "subdomain",
            "recon",
            "legacy",
            "crt.sh",
            "wayback",
            "gau",
            "telegram",
            "bot api",
            "vendor",
        ),
        primary=("external_recon",),
        companions=("asset_discovery", "infrastructure_lifecycle", "subdomain_takeover", "rea"),
        tools=("subfinder", "gau", "alterx", "dnsx", "httpx"),
        why="Map forgotten subdomains, third-party vendors, and leaked bot/cloud tokens.",
    ),
    SkillRoute(
        scenario="Stuck / dead-end / no leads",
        triggers=(
            "stuck",
            "dead end",
            "dead-end",
            "no leads",
            "nothing found",
            "blocked",
            "simulate",
        ),
        primary=("adversarial_simulation",),
        companions=("patch_diff", "post_exploitation", "bug_bounty_methodology"),
        tools=("get_target_graph", "web_search"),
        why="Simulate developer shortcuts, stack CVEs, and attack chains before concluding.",
    ),
)

_WORD_RE = re.compile(r"[a-z0-9_.+-]+")


def _score_route(route: SkillRoute, query_lower: str, query_tokens: set[str]) -> int:
    score = 0
    for trigger in route.triggers:
        trig = trigger.lower()
        if " " in trig or "." in trig or "-" in trig or "_" in trig:
            if trig in query_lower:
                score += 4
        elif trig in query_tokens:
            score += 3
        elif len(trig) >= 4 and trig in query_lower:
            score += 1
    for skill in (*route.primary, *route.companions):
        if skill.lower() in query_tokens:
            score += 3
    return score


def recommend(
    signal: str,
    *,
    already_loaded: list[str] | None = None,
    max_primary: int = 4,
    max_companions: int = 6,
) -> dict[str, Any]:
    """Recommend primary skills, companion skills, and tools/MCPs for ``signal``."""
    query_lower = (signal or "").strip().lower()
    if not query_lower:
        return {
            "load_first": [],
            "also_pair_with": [],
            "tools_and_mcps": [],
            "matched_scenarios": [],
            "hint": (
                "Pass a target signal, stack, endpoint, or symptom "
                "(e.g. 'wordpress login upload')."
            ),
        }

    query_tokens = set(_WORD_RE.findall(query_lower))
    loaded_set = {s.strip().lower() for s in (already_loaded or []) if s and s.strip()}

    scored = sorted(
        (
            (score, route)
            for route in ROUTES
            if (score := _score_route(route, query_lower, query_tokens)) > 0
        ),
        key=lambda pair: pair[0],
        reverse=True,
    )

    if not scored:
        return {
            "load_first": ["skill_router"],
            "also_pair_with": ["external_recon", "adversarial_simulation"],
            "tools_and_mcps": ["httpx", "web_search"],
            "matched_scenarios": [],
            "hint": "No exact route matched; load `skill_router` to pick the closest domain.",
        }

    primary: list[str] = []
    companions: list[str] = []
    tools: list[str] = []
    scenarios: list[dict[str, str]] = []

    for _, route in scored[:4]:
        scenarios.append({"scenario": route.scenario, "why": route.why})
        for skill in route.primary:
            if skill not in primary and skill.lower() not in loaded_set:
                primary.append(skill)
        for skill in route.companions:
            if skill not in companions and skill not in primary and skill.lower() not in loaded_set:
                companions.append(skill)
        for tool in route.tools:
            if tool not in tools:
                tools.append(tool)

    return {
        "load_first": primary[:max_primary],
        "also_pair_with": companions[:max_companions],
        "tools_and_mcps": tools,
        "matched_scenarios": scenarios,
    }


def format_companion_hint(loaded_skills: list[str]) -> str:
    """Return a concise companion-skill & tool suggestion footer for ``load_skill``."""
    loaded_set = {s.strip().lower() for s in loaded_skills if s and s.strip()}
    if not loaded_set:
        return ""
    companions: list[str] = []
    tools: list[str] = []
    for route in ROUTES:
        if any(p.lower() in loaded_set for p in route.primary):
            for c in route.companions:
                if c.lower() not in loaded_set and c not in companions:
                    companions.append(c)
            for t in route.tools:
                if t not in tools:
                    tools.append(t)
    if not companions and not tools:
        return ""
    lines = ["", "---", "> **Recommended next (auto-router):**"]
    if companions:
        lines.append(f"> - Pair with skills: {', '.join(f'`{c}`' for c in companions[:5])}")
    if tools:
        lines.append(f"> - Suggested tools/MCPs: {', '.join(f'`{t}`' for t in tools[:5])}")
    return "\n".join(lines)
