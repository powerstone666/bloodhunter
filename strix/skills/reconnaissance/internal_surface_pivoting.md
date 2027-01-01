---
name: internal_surface_pivoting
description: "Internal surface pivoting and infrastructure exposure testing from external applications (SSRF, cloud metadata, reverse-proxy routing, internal DNS/port probing, and exposed management planes)."
---

# External-to-Internal Infrastructure & Network Testing

Use this skill when testing an **external-facing web app or API** to discover and validate access to **internal infrastructure, private networks, localhost services, and cloud metadata** behind it.

## 1. Passive Clues for Internal Topology

Before sending active probes, extract internal hostnames, IPs, and ports from the external app itself:
- **JS bundles, sourcemaps & mobile/API specs:** Search for `*.internal`, `*.local`, `*.corp`, `*.svc.cluster.local`, `10.*`, `172.16-31.*`, `192.168.*`, `127.0.0.1`, and non-standard ports (`8080`, `8443`, `9090`, `9200`, `6379`, `8500`, `10250`).
- **Response headers & errors:** Inspect `Via`, `X-Served-By`, `X-Backend-Server`, `X-Upstream`, `Server`, `Location`, `Content-Security-Policy`, and stack traces in Caido (`list_requests` / `view_request`).
- **Exposed telemetry & management paths:** Probe for `/metrics`, `/actuator`, `/actuator/env`, `/health`, `/info`, `/debug/vars`, `/server-status`, `/_cat/indices`, `/v2/_catalog`, `/api/v1/namespaces` on external hosts and subdomains.

## 2. Reverse-Proxy & Header-Tamper Routing

External reverse proxies, API gateways, and CDNs sometimes route to internal services or trust spoofed client headers:
- Run `replay_tamper_suite(request_id=..., presets=["host_spoof", "infra_headers"])` on key endpoints to test:
  - `Host` / `X-Forwarded-Host` / `X-Host` routing to internal vhosts (`localhost`, `127.0.0.1`, internal service names).
  - `X-Original-URL` / `X-Rewrite-URL` path overrides bypassing gateway ACLs to reach internal `/admin` or `/internal` routes.
  - `X-Forwarded-For: 127.0.0.1` / `X-Real-IP: 127.0.0.1` / `True-Client-IP: 127.0.0.1` bypassing IP-restricted admin/metrics endpoints.
  - `X-Debug: 1`, `Fastly-Debug: 1`, `X-Akamai-Debug: 1`, `X-Forwarded-Proto`/`Port` — inspect `headers_changed` in the tool output for leaked backend IPs, `X-Backend-Server`, `X-Upstream`, `Via`, or cache keys.
- Test path normalization differentials between proxy and backend (`..;/`, `/..%2f`, `/%2e%2e/`) only when targeting in-scope routes.

## 3. Pivoting into Internal Networks via App Features (SSRF)

Target URL fetchers, webhooks, image/avatar/document/PDF generators, link previews, OAuth `jku`/`x5u`/JWKS URLs, XML/XXE, and SVG renderers:

1. **Fingerprint egress first (`allocate_oob_probe` + `poll_oob_interactions`):**
   - Confirm whether the server makes outbound DNS/HTTP requests, its source IP/ASN, HTTP client `User-Agent`, and whether it follows `301`/`302`/`307` redirects.
2. **Probe high-value internal targets (bounded, never blind-scan `/8`s):**
   - **Loopback & local services:** `http://127.0.0.1:<port>/`, `http://localhost:<port>/`, `http://[::1]:<port>/` across ports observed in clues or common internal services (`80`, `443`, `2375`, `3000`, `5000`, `6379`, `6443`, `8000`, `8080`, `8443`, `8500`, `9000`, `9090`, `9200`, `10250`).
   - **Cloud metadata (read-only checks first):**
     - AWS IMDSv1: `http://169.254.169.254/latest/meta-data/iam/security-credentials/`
     - AWS ECS Task Metadata: `http://169.254.170.2/v2/metadata`
     - GCP: `http://metadata.google.internal/computeMetadata/v1/` (requires `Metadata-Flavor: Google`)
     - Azure: `http://169.254.169.254/metadata/instance?api-version=2021-02-01` (requires `Metadata: true`)
   - **Container / Kubernetes internal DNS:** `https://kubernetes.default.svc/api`, `http://etcd.kube-system.svc.cluster.local:2379/version`.
3. **Filter & allowlist bypasses (when direct private IPs are blocked):**
   - HTTP `302`/`307` redirect from an external URL you control to `http://127.0.0.1:...` or `http://169.254.169.254/...`.
   - Alternative IP notations (`http://2130706433/`, `http://0x7f000001/`, `http://[::ffff:127.0.0.1]/`, `http://0/`).
   - URL parser differentials (`https://allowed.example@127.0.0.1/`, `https://127.0.0.1#@allowed.example`).
   - DNS rebinding when the validator resolves before the fetcher does.

## 4. Mandatory Post-SSRF Depth Checklist (Do Not Stop at a Ping)

Once you confirm an SSRF sink, **do not immediately finish and move on** — systematically verify its real blast radius (read-only) before reporting:

1. **Classify the sink:** blind OOB DNS/HTTP only, error/timing port oracle, or full-read HTTP response (and check whether you control method, headers, or redirects).
2. **If private/loopback targets are blocked, test filter bypasses:** `302`/`307` redirect from an attacker-controlled URL, alternate IP notations (`2130706433`, `0x7f000001`, `[::ffff:127.0.0.1]`), URL parser differentials, and DNS rebinding.
3. **Cloud metadata (read-only):** verify AWS IMDSv1 (`169.254.169.254/latest/meta-data/`), ECS (`169.254.170.2`), GCP (`metadata.google.internal` with `Metadata-Flavor: Google`), and Azure (`Metadata: true`). Record whether IMDSv2 (`401`) or header enforcement blocks access.
4. **Loopback & internal services (bounded, read-only):** probe ports from passive clues plus high-value HTTP/management surfaces (e.g., `/health`, `/metrics`, `/actuator`, `9200/_cat/indices`, `8161/api/jolokia/version`, `15672/api/overview`, `2375/version`, `10255/pods`, `8500/v1/status/leader`, `6379` banner/info) to establish which internal services are actually reachable.
5. **Scheme & local-file handling (read-only):** check whether non-HTTP schemes (`file://`, `dict://`, `gopher://`) are disabled by the HTTP client or permitted (without reading/dumping unrelated secrets or modifying host state).
6. **Confirm before any non-read action:** in interactive mode, always pause and ask via `wait_for_user` before any state-changing, write, query-mutating, or exec-level test against an internal service or database.

## 5. Validation & False-Positive Discipline

- **Distinguish impact levels clearly:**
  - *Blind OOB DNS/HTTP ping* (proves outbound SSRF, not internal reachability)
  - *Timing / port-state oracle* (open vs. closed internal port via response time or error message)
  - *Full-read SSRF / internal response* (proves internal service or metadata content is returned)
- **IMDSv2:** A `401 Unauthorized` from `169.254.169.254` means IMDSv2 is enforced—do not report metadata compromise unless you can actually obtain a token (`PUT /latest/api/token`) and read metadata.
- **Confirmation rule:** In interactive mode, ask for confirmation via `wait_for_user` before any non-read / state-changing internal operation (e.g., `POST`/`PUT`/`DELETE` to an internal service or Redis/Docker write).
