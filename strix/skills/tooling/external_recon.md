---
name: external_recon
description: "Active recon and exploration workflow using katana, ffuf, httpx, subfinder, nmap/naabu, Shodan, and WPScan with manual validation discipline."
---

# Recon, Exploration & External Tooling

## 1. Recon & Exploration

Actively explore the application to map its full attack surface:
- Discover endpoints, parameters, and APIs.
- Identify user roles and multi-step workflows.
- Enumerate hidden and test endpoints.
- Analyze JavaScript files for routes, secrets, and API schemas.
- Inspect raw request/response behavior.

Use core recon tools intentionally:
- `subfinder` -> passive subdomain enumeration
- `gau` -> historical/legacy URLs and subdomains from Wayback Machine, CommonCrawl, OTX, URLScan
- `alterx` -> pattern-based subdomain permutations (`old-`, `legacy-`, `v1-`, `dev-`, `staging-`)
- `dnsx` -> wildcard-filtered DNS resolution & CNAME/TXT extraction
- `httpx` -> HTTP probing, tech detection, and CDN/WAF fingerprinting
- `katana` -> crawling
- `ffuf` -> content and parameter discovery
- `nmap` / `naabu` -> port and service discovery

## 1b. Legacy & Forgotten Subdomain Pipeline

When testing a target that has hardened new sites alongside potentially forgotten legacy sites:
1. **Collect passive + historical subdomains**:
   - Combine `subfinder -d <domain> -all -silent`, `crt.sh` JSON, and `gau --subs <domain>` (extracting unique hostnames) so decommissioned or unlinked old subdomains are captured.
2. **Generate legacy/environment permutations**:
   - Pipe discovered hosts into `alterx -silent` to probe likely legacy/staging variants (`old-*`, `legacy-*`, `v1-*`, `dev-*`, `staging-*`, `admin-*`).
3. **Resolve & filter wildcards**:
   - Run `dnsx -silent -a -cname -resp` to drop wildcard noise and flag dangling CNAMEs for `subdomain_takeover` verification.
4. **Separate hardened modern sites from forgotten legacy targets**:
   - Probe live hosts with `httpx -silent -title -status-code -tech-detect -cdn`. Prioritize hosts **without** modern CDN/WAF protection, running older stacks/CMS/APIs, or exposing dev/staging panels.
5. **Persist & test thoroughly**:
   - Record each live legacy host with `record_target_fact(category="asset", status="open")` and test it end-to-end (live CVE lookup via `web_search`/`vulnx`, auth/IDOR/injection/misconfig checks), reporting only verified, exploitable impact.

## 1c. Third-Party Vendor & Supply-Chain Mapping

- **Inventory external integrations:** Extract every third-party vendor domain, webhook URL, storage bucket (S3, Azure Blob, GCS, Firebase), CDN, and SaaS SDK from JS bundles, mobile apps (`rea`), `Content-Security-Policy`, and HTML.
- **Scan for leaked bot, messaging & third-party API tokens:** Use `gitleaks`, `rg`, or `rea` `search_strings` across JS bundles, APKs, HTML, and repos for:
  - **Messaging / Bot APIs:** Telegram Bot tokens (`api.telegram.org/bot...`, `\d{8,10}:AA[A-Za-z0-9_-]{33}`), Slack (`xoxb-`, `xoxp-`, `hooks.slack.com/services/`), Discord webhooks (`discord.com/api/webhooks/`), WhatsApp/Twilio/SendGrid/Mailgun keys.
  - **Cloud, AI & SaaS APIs:** Google `AIza...` (test Gemini API access too), AWS (`AKIA...`), Azure SAS (`?sv=...&sig=...`), GitHub/GitLab (`ghp_`, `github_pat_`, `glpat-`), Stripe/Razorpay (`sk_live_`, `rzp_live_`), Shopify (`shpat_`), and OpenAI/Anthropic/HuggingFace (`sk-`, `hf_`).
- **Check target-side exposure without attacking out-of-scope vendors:**
  - Flag leaked vendor API keys, bot tokens, SAS tokens, or webhook secrets embedded in the target's client code (validate read-only scope such as `getMe` / `models` / `auth.test` only where authorized, or report the secret exposure directly).
  - Check for overly broad `CORS` / `CSP` / `postMessage` trust granted to third-party origins, and load `infrastructure_lifecycle` / `subdomain_takeover` if a referenced vendor domain or bucket is expired or dangling.

## 1d. High-Risk Edge Brokers, OT & Steal-and-Leak Triage

Prioritize high-velocity initial-access and mass-exfiltration surfaces early so defenders find them before automated/AI attackers do:
- **Exposed middleware, brokers & OT:** When `naabu`/`nmap` or Shodan reveals `8161`/`61616` (ActiveMQ), `15672` (RabbitMQ), `8083`/`9092` (Kafka), `1883` (MQTT), or OT/building-control interfaces (`502`, `47808`, `4840`, `1911`), load `message_brokers_ot` for safe read-only fingerprinting and CVE verification.
- **Steal-and-leak & bulk-export exposure:** Check `ffuf` / `gau` / JS routes for unauthenticated `/export`, `/backup`, `/dump`, `.sql`, `.bak`, `.tar.gz`, `terraform.tfstate`, `.env`, and listable cloud buckets (`aws.md`, `gcp.md`, `azure.md`). Verify read-only existence without downloading bulk sensitive customer data.

## 1e. Acquisition, Subsidiary & Developer-Drift Mapping

On hardened HackerOne/Bugcrowd targets, the main apex app is heavily defended. Higher-yield surface often lives in **acquired companies** and **newly shipped code**:
- **Trace acquisitions & subsidiaries** (only when authorized within program scope): use `web_search`, corporate filings/announcements, ASN lookups, and historical WHOIS to spot acquired brands sitting on separate cloud accounts or CDN tenants with weaker security maturity than the main app.
- **Mine JS chunks for unlinked routes & feature flags:** extract internal API paths, legacy `/api/v0/` / `/debug/` endpoints, and GraphQL persisted queries from `_next/static`, Webpack, or Vite bundles, then persist them with `snapshot_api_surface` (and check `diff_api_surface` on repeat scans to prioritize newly added routes/params first).

## 2. Scanner & SAST Usage Discipline

- `sqlmap` -> use **only** when a concrete injection signal already exists.
- `nuclei` -> treat matches as **hypotheses only**; always verify impact manually.
- `opengrep` / `semgrep` -> run when source code is available, then trace and confirm reachability.

Always validate scanner output manually before reporting.

## 2b. CVE Triage & Root-Cause Verification (After `vulnx` / `trivy` / `nuclei`)

Never stop at a bare CVE ID or version match. For every candidate CVE:
1. **Pull authoritative advisory & root cause:** Run `web_search("<CVE-ID> advisory root cause affected versions fix commit")` and query public advisory APIs when helpful (`vulnx id <CVE-ID>`, `https://api.osv.dev/v1/vulns/<CVE-ID>`, or `https://services.nvd.nist.gov/rest/json/cves/2.0?cveId=<CVE-ID>`).
2. **Establish the 4 facts before testing the target:**
   - **Affected vs. fixed version** (account for distro/vendor backports—a banner version alone can be patched).
   - **Root cause & vulnerable surface** (exact endpoint, plugin, config flag, or component).
   - **Preconditions** (auth required, non-default flag, OS/runtime requirement).
   - **Patch diff** (for open-source targets, load `patch_diff` and read the fixing commit/PR to understand the exact guard that was missing).
3. **Verify safely (read-only / non-destructive):**
   - Check whether the affected component/endpoint is actually enabled and reachable, or inspect an existing safe `nuclei` template to see what benign indicator confirms exposure.
   - Do **not** blindly run untrusted third-party scripts or destructive probes; if runtime exposure cannot be safely proved, keep it honest—file lockfile-verified CVEs via `create_dependency_report`, or record an unverified hypothesis instead of claiming confirmed RCE/compromise.

## 3. External Recon Tools

### Shodan
Use a configured Shodan API key (e.g., `SHODAN_API_KEY`) when investigating:
- Exposed services and non-standard ports
- Service misconfigurations and banner intelligence

### WPScan
Use WPScan when WordPress is detected (with an API token if available, e.g., `WPSCAN_API_TOKEN`):
- If `wpscan` is not installed in the environment:
  - Install Ruby if missing (`sudo apt install -y ruby-full build-essential ruby-dev`)
  - Install WPScan (`gem install wpscan`)
- Confirm any reported plugin/theme/core findings with reproducible PoCs rather than version-only assumptions.
