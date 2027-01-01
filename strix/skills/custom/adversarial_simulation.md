---
name: adversarial_simulation
description: "Structured dead-end pivot & mental simulation when stuck: simulate the developer's shortcuts, research stack/company CVEs, combine existing low-severity clues into attack chains, and simulate defender blind spots."
---

# Adversarial & Developer Simulation (Dead-End Recovery)

Load this skill whenever you hit a dead end, see repeated clean/blocked responses, or feel tempted to stop with zero findings. Instead of permuting dead payloads, simulate **how the target was built, what it historically leaked, and how separate clues chain together**.

## 1. Developer Simulation ("If I Built This Target")

Ask from the engineering team's perspective:
- **Domain & rushed paths:** What kind of company is this (SaaS, fintech, e-commerce, health, AI)? Which features were likely built under time pressure (legacy `/v1`/`/v2` APIs, admin/staff portals, webhook receivers, coupon/loyalty/referral flows, file/PDF exports, third-party ERP/CRM syncs)?
- **Common developer shortcuts:**
  - Auth checked on the web BFF (`/janus-next-api/`) but forgotten on the legacy backend (`/api/v2/`) or mobile endpoint.
  - Trusting internal-looking headers (`X-Forwarded-For`, `X-Original-URL`, `Host`), client-supplied `user_id`/`org_id`, or `role` fields in JSON.
  - Secrets, staging URLs, or debug flags left in frontend JS bundles, sourcemaps, or mobile apps.

## 2. Stack, Package & Historical Vulnerability Research

- **Recall prior runs:** Call `recall_past_findings(query="<tech or target>", target="<domain>")` and `list_notes` to see what earlier scans or sibling agents already uncovered.
- **Package & CVE lookup:** For every detected framework, gateway, CMS, or JS/Python dependency (`X-Powered-By`, JS bundle manifests, `package.json`, `requirements.txt`), use `web_search` for recent CVEs, default credentials, and known bypasses (e.g., Next.js middleware bypasses, Spring Boot Actuator, Odoo `/jsonrpc`, GraphQL/Swagger exposures).
- **Company footprint:** Search public disclosures, GitHub leaks, or sibling subdomains (`get_subdomain_tracker`)—forgotten staging/dev hosts often lack the WAF and patches of production.

## 3. Attack-Chain Combinator ("What Do I Already Have?")

Review `get_target_graph`, `list_reports`, `list_notes`, and `list_auth_sessions` together:
- **Chain "harmless" clues:**
  - Info disclosure (internal host, API key, user ID) + SSRF / staging host / webhook = unauthorized access.
  - Low-priv session (`user_a`) + `identity_diff` across another subdomain = cross-domain BOLA/IDOR.
  - Open redirect + OAuth `redirect_uri` = token theft.
  - Self-XSS or Markdown rendering + AI/support ticket = stored XSS against staff/admin.

## 4. Defender Blind-Spot Simulation ("If I Secured This App")

- Look at every defense that blocked you (`403` WAF, `401` auth, rate limit, CSRF) and ask: **what adjacent path did the security engineer forget?**
  - Different HTTP verb or `Content-Type` (`replay_tamper_suite` with `verb_tamper`, `content_type`, `host_spoof`)
  - Different API version (`/v1/` vs `/v2/` vs `/graphql` vs `/jsonrpc`)
  - Direct origin IP / sibling subdomain bypassing the CDN/WAF.

Pick the **top 1–2 highest-probability hypotheses** from this simulation and test them cleanly before concluding.
