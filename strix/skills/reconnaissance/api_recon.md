---
name: api_recon
description: "Frontend and live-traffic API reconnaissance: harvest static routes and endpoints from SPA JS bundles, crawl MPA forms/links, map payload parameters and transport shapes, and capture runtime XHR/fetch/WebSocket calls."
---

# API Recon (Endpoint & Parameter Discovery)

Systematically enumerate **backend APIs** (paths, HTTP methods, parameters, transport shapes), **frontend routes**, and **UI trigger points** on an authorized target before vulnerability testing.

## 1. Classify Target Architecture

Inspect the entry HTML first:
- **SPA** (empty root shell + `<div id="app">` / `<div id="root">` + JS chunks): focus on static bundle harvesting + runtime browser capture.
- **MPA** (server-rendered HTML + `<form>` tags): crawl links and forms (`katana`, `httpx`), capturing inline endpoints and form fields.

## 2. Static JS Bundle Harvesting

Do not load large minified bundles (`index-*.js` >100 KB) directly into context; extract with targeted commands or `rea`:

- **With `rea` MCP**: use `analyze_javascript_application` (`detail: "summary"` first) on downloaded bundles/ASARs to extract routes, API origins, and call graphs.
- **With CLI tools**:
  - Crawl and collect JS assets with `katana -u <url> -jc -kf all -o urls.txt`.
  - Extract candidate paths and query/body keys from downloaded JS chunks with bounded `grep`/`rg` (`| head -n 30`).
  - Check common schema locations (`/openapi.json`, `/swagger.json`, `/v3/api-docs`, `/graphql`, `/api-docs`).

## 3. Parameter & Transport Mapping

For each discovered endpoint, identify:
- **Transport**: `query`, `json` (`params`/`data`/`body`), `form` (`urlencoded`/`FormData`), `multipart`, `graphql` (`variables`), `path` (`/users/:id`), or `encrypted`/`signed`.
- **Assembly & validation**: inspect form submit handlers, `axios`/fetch interceptors (global headers like `Authorization`, `X-Tenant-Id`, request signatures), and schema validators (`zod`, `yup`, OpenAPI clients).
- **Required vs. optional**: do not infer required/optional from a single sample—compare multiple requests or validation error responses.

## 4. Runtime Capture

Use `agent_browser` (or `rea`'s `capture_browser_scenario` when available) to exercise UI tabs, modals, tables, and filters while recording outbound `fetch`/`XHR`/WebSocket/SSE requests:
- Watch for dynamically constructed URLs, GraphQL operations, and role/permission-gated routes.
- Avoid destructive actions (bulk deletes, exports, state-destroying clicks) during pure recon.
- Feed discovered endpoints and methods into `api_spec_testing` or targeted vulnerability testing (`idor`, `broken_function_level_authorization`, `sql_injection`, etc.).
