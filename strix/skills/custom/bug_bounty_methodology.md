---
name: bug_bounty_methodology
description: "Balanced bug bounty execution model, hypothesis-driven pivoting, strict exploitation verification gates, false-positive prevention, and curl-first PoC reporting."
---

# Bug Bounty Methodology & Verification

## 0. Program-URL Intake (Read Full Scope First)

When given a bug bounty / VDP program page (e.g., `hackerone.com/<program>`, `bugcrowd.com/<program>`, `intigriti.com/...`, `yeswehack.com/...`, `immunefi.com/...`):

1. **Never test the platform itself** — do not run scanners, fuzzers, or probes against `hackerone.com`, `bugcrowd.com`, etc.
2. **Read the entire program page first** — use `agent-browser` to load dynamic scope/policy tabs (e.g., `/policy_scopes`) and `web_search` if needed. Capture:
   - Every **in-scope** domain, wildcard, API, mobile app, or repo
   - Every **out-of-scope** asset and excluded vulnerability class
   - Required **custom `User-Agent` / headers**, rate limits, and safe-harbor rules
   - Signup/test-account instructions and reward focus areas
3. **Map & persist before probing** — save the parsed scope/rules via `create_note` and `save_threat_model`, register in-scope hosts via `track_subdomains`, and set any required custom header/`User-Agent` via `add_rewrite_rule`.
4. **Test only the in-scope assets** — respect every exclusion and rate limit; do not stop after reading the policy.

## 1. Objective & Core Principle

Identify **real, exploitable vulnerabilities** with:
- Verified behavior
- Observable impact
- Reproducible steps

A vulnerability is valid **only** if it produces a real effect and breaks a security boundary. If impact is not observed, **do not report**.

Cases that are **not acceptable without proof of exploitation**:
- Reporting CSRF without demonstrating a working exploit or real impact
- Identifying insecure token storage without proving account takeover or session abuse
- Noting open or exposed ports without confirming accessible or exploitable services
- Suggesting phishing or social engineering scenarios without a direct, testable vulnerability

## 2. Execution Model

Follow the iterative loop:

`Recon -> Understand -> Hypothesize -> Test -> Verify -> Report -> Pivot`

## 3. Hypothesis & Out-of-the-Box Thinking

Form concrete hypotheses (these are hypotheses, not findings yet):
- What assumptions does the system make?
- Can I act as another user?
- Can I manipulate workflow order?
- Can I reuse or tamper with requests?

Probe across core classes: IDOR, business logic flaws, injection (SQL/NoSQL/SSTI/RCE), XSS, CSRF, and auth bypass.

When standard tests fail, pivot creatively:
- Try alternative attack paths and test APIs directly instead of the UI.
- Modify request structure (Content-Type, JSON vs form, arrays, nested objects).
- Change roles/users, break workflow sequence, and explore hidden/test endpoints.
- If one vulnerability class is absent, search for its equivalent:
  - No SQLi -> NoSQL / GraphQL
  - No auth bypass -> IDOR
  - No endpoint -> hidden / test route

## 4. Verification Gates (Critical)

Before reporting, confirm:
- **Access Control**: Can you access or modify another user's data?
- **Injection**: Does backend behavior change or data leak?
- **XSS**: Does JavaScript actually execute in a relevant context?
- **CSRF**: Can a real state-changing action be forced successfully?
- **RCE / SSTI**: Is execution confirmed or directly observable?

If **NO** -> discard.

## 5. Chaining & False Positive Prevention

- Only chain vulnerabilities if **each step is individually verified**.
- Never report assumptions, tool-only findings, or unverified behavior.
- If unsure -> retest or discard.

## 6. Reporting Requirements

Every finding must include:
- Clear Proof of Concept (PoC) — include **all four runnable variants** in `poc_script_code`:
  1. `curl` command(s)
  2. Python script
  3. TypeScript script
  4. Complete, standalone Node.js script
- Endpoint and payload
- Step-by-step reproducibility
- Observed result and demonstrable impact
- Raw exposed credentials used, if any were discovered in scope
