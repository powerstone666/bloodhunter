---
name: skill_router
description: "Central routing table mapping target signals, stacks, protocols, and dead-ends to primary skills, companion skills, and recommended tools/MCPs."
---

# Skill, Tool & MCP Routing Table

Treat this table like a checklist: when a target signal matches, load the **Load First** skill(s) before testing, and pair them with the **Also Pair With** skills and tools (don't skip skills because you assume baseline knowledge is enough).

| Target / Signal | Load First (Primary) | Also Pair With | Tools / MCPs |
| --- | --- | --- | --- |
| Login, signup, MFA, session cookies, JWT, SSO | `auth_login_testing`, `authentication_jwt` | `oauth`, `password_reset`, `csrf` | `agent-browser`, `identity_diff`, `replay_tamper_suite` |
| Password reset, forgot-password, magic link, OTP | `password_reset` | `auth_login_testing`, `race_conditions`, `idor` | `replay_tamper_suite`, `allocate_oob_probe` |
| OAuth / OIDC / Auth0 / SAML / PKCE / callback | `oauth`, `saml` | `auth0`, `open_redirect`, `csrf`, `xxe` | `identity_diff`, `agent-browser` |
| REST API spec, OpenAPI, Swagger, Postman | `api_spec_testing` | `api_recon`, `idor`, `broken_function_level_authorization`, `rea` | `identity_diff`, `replay_tamper_suite` |
| GraphQL endpoint, introspection, mutations | `graphql` | `idor`, `broken_function_level_authorization`, `query_language_injection` | `identity_diff`, `replay_tamper_suite` |
| JSON-RPC / batch RPC / HJSON | `json_rpc` | `broken_function_level_authorization`, `mass_assignment`, `race_conditions` | `replay_tamper_suite`, `identity_diff` |
| Payments, coupons, wallet, banking, beneficiary, quotas | `business_logic` | `race_conditions`, `idor`, `mass_assignment` | `replay_tamper_suite`, `identity_diff` |
| Bulk export, backup, `.env`, `.sql`, `tfstate`, secrets | `information_disclosure` | `external_recon`, `aws` / `gcp` / `azure` | `ffuf`, `httpx`, `web_search` |
| SQL / database query error / search filter | `sql_injection` | `nosql_injection`, `sqlmap` | `sqlmap` (only after concrete signal) |
| File upload, avatar, PDF/DOCX import, SVG | `insecure_file_uploads` | `path_traversal_lfi_rfi`, `xss`, `xxe`, `ssrf` | `allocate_oob_probe`, `replay_tamper_suite` |
| URL fetcher, webhook, preview, proxy, metadata | `ssrf` | `internal_surface_pivoting`, `header_injection` | `allocate_oob_probe`, `replay_tamper_suite` |
| Reverse proxy, CDN, cache, `Host` / `X-Forwarded-*` | `web_cache_poisoning`, `header_injection` | `http_request_smuggling`, `internal_surface_pivoting` | `replay_tamper_suite` (`infra_headers`, `host_spoof`) |
| LLM chat, AI assistant, prompt injection, jailbreak | `llm_applications`, `llm_prompt_injection` | `conversational_idor_ato`, `ai_memory_poisoning`, `reasoning_trace_extraction` | `agent-browser`, `identity_diff` |
| MCP server, SSE/Streamable HTTP, agent tools | `mcp_security`, `agentic_system_security` | `oauth`, `ssrf`, `path_traversal_lfi_rfi` | `list_mcps`, `search_mcp_tools` |
| WebMCP, `modelContext`, page-registered agent tools | `webmcp` | `idor`, `broken_function_level_authorization`, `llm_prompt_injection` | `agent-browser`, `identity_diff` |
| LiteLLM, Ollama, vLLM, TGI, Triton, LocalAI | `ai_gateway_serving` | `ssrf`, `llm_applications`, `embedded_ml_security` | `httpx`, `allocate_oob_probe` |
| RAG, embeddings, Qdrant, Chroma, Weaviate, Milvus | `rag_vector_security` | `llm_prompt_injection`, `idor`, `information_disclosure` | `identity_diff`, `replay_tamper_suite` |
| MLflow, Ray, Gradio, Streamlit, Jupyter, ComfyUI | `mlops_pipeline_security` | `insecure_deserialization`, `rce`, `dependency_cve_scanning` | `httpx`, `nuclei` |
| ONNX, TFLite, CoreML, PyTorch, sklearn classifiers | `embedded_ml_security` | `insecure_deserialization`, `mlops_pipeline_security`, `rea` | `rea` MCP (`inspect_model_artifact`), `python` |
| Firebase (Firestore, RTDB, Storage, Auth) | `firebase` | `auth_login_testing`, `broken_function_level_authorization`, `dependency_cve_scanning`, `rea` | `web_search`, `identity_diff` |
| Supabase (PostgREST, RLS, Edge Functions) | `supabase` | `auth_login_testing`, `sql_injection`, `idor` | `identity_diff`, `replay_tamper_suite` |
| WordPress, WooCommerce, plugins, themes | `wordpress` | `php`, `sql_injection`, `insecure_file_uploads` | `wpscan`, `ffuf`, `nuclei` |
| Shopify, App Proxy, Liquid, custom apps/themes | `shopify` | `xss`, `ssti`, `idor`, `race_conditions` | `agent-browser`, `replay_tamper_suite` |
| PHP app, `composer.lock`, LFI, deserialization | `php` | `path_traversal_lfi_rfi`, `insecure_deserialization`, `dependency_cve_scanning` | `osv-scanner`, `opengrep` |
| Next.js, NestJS, FastAPI, Django, Spring Boot | Matching framework skill | `semantic_confusion`, `prototype_pollution` / `ssti`, `dependency_cve_scanning` | `opengrep`, `trivy` |
| Web3, dApp, Solidity, EVM, wallet SIWE, RPC | `web3_security` | `authentication_jwt`, `business_logic`, `race_conditions` | `web_search`, `python` |
| ActiveMQ, RabbitMQ, Kafka, MQTT, Modbus, BACnet, OT | `message_brokers_ot` | `internal_surface_pivoting`, `grafana_prometheus`, `insecure_deserialization` | `naabu`, `nmap`, `web_search` |
| Grafana, Prometheus, Alertmanager, `/metrics` | `grafana_prometheus` | `internal_surface_pivoting`, `kubernetes`, `ssrf` | `httpx`, `replay_tamper_suite` |
| Lockfiles, `package.json`, `requirements.txt`, CI/CD | `dependency_cve_scanning` | `npx_confusion`, `source_aware_sast`, `third_party_code_review`, `rea` | `trivy`, `osv-scanner`, `opengrep` |
| Web JS bundle, minified/obfuscated chunk, `.wasm`, Electron `app.asar`, Protobuf | `rea` | `api_recon`, `electron_desktop_apps`, `information_disclosure` | `rea` MCP (`analyze_web_bundle`, `analyze_javascript_application`, `recover_javascript_sources`, `compare_static_and_observed_endpoints`, `inspect_wasm_artifact`) |
| Android APK/AAB, DEX, native `.so`, JNI, ADB device, Frida | `rea`, `android_surface` | `android_device`, `api_recon`, `information_disclosure` | `rea` MCP (`inspect_android_package`, `decode_android_resources`, `search_android_classes`, `inspect_android_jni_bindings`, `pull_adb_package`) |
| iOS IPA, Mach-O, PE, ELF, Go/Rust binary, firmware | `rea` | `dependency_cve_scanning`, `information_disclosure` | `rea` MCP (`open_binary`, `inspect_artifact`, `search_strings`, `inspect_macho`) |
| Subdomains, legacy hosts, external recon, WAF | `external_recon` | `asset_discovery`, `infrastructure_lifecycle`, `subdomain_takeover`, `rea` | `subfinder`, `gau`, `alterx`, `dnsx`, `httpx` |
| Dead-end / stuck / no leads after recon | `adversarial_simulation` | `patch_diff`, `post_exploitation`, `bug_bounty_methodology` | `get_target_graph`, `web_search` |
