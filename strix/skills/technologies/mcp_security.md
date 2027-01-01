---
name: mcp_security
description: "MCP (Model Context Protocol) server security testing: Streamable HTTP/SSE handshakes, OAuth DCR/audience bypass, token reuse, tool argument injection, resource URI traversal, and tool poisoning."
---

# MCP Server Security Testing

Do not stop at a single unauthenticated `401` on an MCP endpoint—test transport handshakes, OAuth metadata, app-token reuse, and every advertised tool/resource.

1. **Detect transport & handshake:**
   - **Streamable HTTP (`POST /mcp`):** send `{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"probe","version":"1.0"}}}` with `Accept: application/json, text/event-stream`.
   - **Legacy SSE (`GET /sse`):** read the `endpoint` event URL, then `POST` `initialize` → `notifications/initialized` → `tools/list`, `resources/list`, `prompts/list`.
2. **Auth & OAuth bypasses when unauth returns `401`/`403`:**
   - Check `WWW-Authenticate` and `/.well-known/oauth-protected-resource` / `/.well-known/oauth-authorization-server` for Dynamic Client Registration (DCR), open `redirect_uri`, or missing `resource` audience validation.
   - Reuse captured app tokens (`get_auth_session`) and run `identity_diff` / `replay_tamper_suite(..., presets=["missing_auth", "host_spoof"])` to test accepted app JWTs or `Host: localhost` / `Origin` spoofing.
3. **Tool & resource exploitation:**
   - **Tool argument injection:** test `path` traversal (`../../etc/passwd`), `url` SSRF (`allocate_oob_probe`), `query` SQL/NoSQL injection, and cross-tenant IDs (`tenant_id`, `user_id`, `workspace_id`) on `tools/call`.
   - **Resource URI traversal:** test `resources/read` with `file:///`, `../`, or swapped tenant URIs.
   - **Tool poisoning:** inspect `tools/list` descriptions and `resources/read` outputs for embedded instructions.
