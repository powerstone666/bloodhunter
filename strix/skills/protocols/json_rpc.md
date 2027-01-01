---
name: json_rpc
description: "JSON-RPC 2.0 security testing across web, Odoo, MCP, and Web3 RPCs: method discovery, batch-array rate-limit/auth bypass, BFLA, params type confusion, and content-type CSRF."
---

# JSON-RPC 2.0 Security Testing

JSON-RPC 2.0 is widely used in web backends (Odoo `/jsonrpc`), AI/MCP servers (`/mcp`), Web3 nodes, and internal microservices. Because every call hits a single endpoint (`POST /jsonrpc`), standard URL-based ACLs, WAFs, and rate limiters often miss method-level authorization and batching flaws.

## 1. Endpoint & Method Discovery

- Probe common paths: `/jsonrpc`, `/rpc`, `/api/rpc`, `/api/jsonrpc`, `/v1/rpc`, `/mcp`.
- Check for built-in introspection:
  - `{"jsonrpc":"2.0","id":1,"method":"rpc.discover"}` (OpenRPC)
  - `{"jsonrpc":"2.0","id":1,"method":"system.listMethods"}` / `system.describe`
- Infer hidden methods from error differentials (`-32601 Method not found` vs. `-32602 Invalid params` vs. `-32000 Unauthorized`).

## 2. Batching & Authorization Bypass (BFLA / IDOR)

- **Batch array abuse:** Send an array of calls in a single HTTP `POST` (`[{"jsonrpc":"2.0","id":1,"method":"..."},{"jsonrpc":"2.0","id":2,"method":"..."}]`):
  - Test whether per-request rate limits (login, OTP, password reset) only count 1 HTTP request per batch.
  - Mix an allowed method (`id: 1`) with a privileged/admin method (`id: 2`) to test whether auth middleware checks only the first element.
- **Method-level BFLA & service spoofing:**
  - Replay captured JSON-RPC calls across roles (`user_a`, `user_b`, `anon`) with `identity_diff` and `repeat_request(..., json_patch=...)`.
  - Test privileged namespaces/services (`admin.*`, `db.*`, `system.*`, `debug.*`, `internal.*`) or user-ID swaps inside `params`.

## 3. `params` Type Confusion & Injection

- **Positional vs. named `params`:** Swap `params` between array (`[1, "val"]`) and object (`{"id": 1, "name": "val"}`) to bypass schema validators that only inspect one shape.
- **Extra/hidden parameters:** Inject `role`, `is_admin`, `tenant_id`, `user_id`, or `uid` inside `params` objects (mass assignment).
- **Downstream sinks:** Test SQLi/NoSQLi, path traversal, and SSRF (`allocate_oob_probe`) inside nested `params` values.

## 4. Transport & CSRF Bypass

- Run `replay_tamper_suite(request_id=..., presets=["content_type", "missing_csrf"])` to check if the JSON-RPC endpoint accepts `Content-Type: text/plain` (simple cross-origin CORS/CSRF without preflight) or omits `Origin`/`Referer`/CSRF checks.
