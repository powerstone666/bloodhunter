---
name: auth_login_testing
description: "Specialized authentication, login, SSO/IdP, OTP, session persistence, and JWT inspection playbook using Strix's auth session tools."
---

# Authentication, Login & Session Testing

Use Strix's dedicated auth session tools (`list_auth_sessions`, `get_auth_session`, `save_auth_session`, `clear_auth_session`, `inspect_auth_token`) so the scan authenticates **once per role** and every subagent reuses live tokens cleanly.

## 1. Reuse Before Logging In

1. **Always call `list_auth_sessions` first.** If a valid, non-expired session already exists for the role you need (`user_a`, `user_b`, `admin`), call `get_auth_session(actor=...)` and reuse its `headers`, `cookies`, or `identity_diff_actor` directly.
2. If a saved session returns `401`/`403` or `is_expired: true`, call `clear_auth_session(actor=...)`, re-authenticate once, and update it with `save_auth_session`.
3. Never spawn multiple subagents to log into the same account in parallel—have one login flow save the session, then share it.

## 2. Reliable Login Workflows by App Type

Pick the lightest method that completes the target's real auth flow:

### A. API / JSON / Form Login (`repeat_request` or `curl`)
- Inspect the login endpoint in Caido (`list_requests` / `view_request`) first so you match exact headers (`Origin`, `Referer`, `Content-Type`, CSRF token, or `X-Requested-With`).
- For CSRF-protected forms: `GET` the login page with a cookie jar (`curl -c cookies.txt -b cookies.txt`), extract the hidden CSRF input or meta tag, then `POST` credentials with the same cookie jar.
- Save the resulting `Set-Cookie` values or JSON `access_token` / `id_token` via `save_auth_session`.

### B. SPA / SSO / Firebase / Auth0 / Cognito / OIDC (`agent_browser`)
When login uses PKCE, redirects, reCAPTCHA, WebAuthn, or JS-constructed tokens:
1. Drive the login form in `agent_browser` (or inspect network requests in Caido).
2. After login succeeds, extract **all** active auth artifacts from the browser/proxy:
   - `document.cookie` / Caido `Cookie` header (for HTTP-only session cookies, read the captured `Cookie` header from `view_request` on the next authenticated API call!)
   - `localStorage` / `sessionStorage` / IndexedDB keys (e.g., `firebase:authUser:*`, `@@auth0spajs@@*`, `CognitoIdentityServiceProvider.*`, `access_token`, `id_token`)
   - `Authorization: Bearer ...` from the first authenticated XHR/fetch in Caido.
3. Call `inspect_auth_token` on any JWT to verify `exp`, `iss`, `aud`, `sub`, and role/tenant claims.
4. Store the verified credentials with `save_auth_session(actor=..., target=..., headers=..., cookies=..., bearer_token=..., role=..., username=...)`.

### C. Disposable Email & OTP Flows (`mail.tm`)
When self-registration, magic-link, or email OTP is required:
- `GET https://api.mail.tm/domains` -> pick an active domain.
- `POST https://api.mail.tm/accounts` -> `{"address": "<human-like>@<domain>", "password": "<password>"}`.
  - **Username rule**: never use `strix`, `test`, `pentest`, `scanner`, `security`, `bugbounty`, or `demo` in the local-part; use a realistic name + digits (e.g., `arjun.mehta92@<domain>`).
- `POST https://api.mail.tm/token` -> get Bearer token.
- `GET https://api.mail.tm/messages` and `GET /messages/{id}` -> extract verification link or OTP.
- Limit to **1–2 accounts per role** and register them with `register_test_object`.

**OTP Brute-Force Safeguard**: **NEVER** brute-force OTPs longer than 4 digits. Only test bounded OTP guessing when the code is `<= 4` digits, and stop immediately if rate-limiting or lockout triggers.

**Scoped Login Subagent Rule**: If spawned solely to authenticate and return credentials, complete login on the target app, call `save_auth_session`, return the `actor` name and session summary, and call `agent_finish` immediately.

### D. Mobile / Phone OTP Flows (Shared Temp Numbers & Bypasses)
When a target requires a mobile number + SMS OTP:
1. **Use a free public shared temp-SMS number (like `mail.tm` for phones):**
   - Use `web_search` or `web_get_contents` / `curl` to pick an active free public receive-SMS number matching the target's supported country code (never attempt to bypass CAPTCHAs or anti-bot gates if a site blocks automated access).
   - Poll the number's public inbox page/endpoint for the incoming SMS OTP; if the number is already registered or blocked by the target, try another country/number or ask the user via `wait_for_user` in interactive mode.
   - Because public temp-SMS inboxes are shared, never send real user credentials or sensitive data to them—use them strictly for disposable test accounts.
2. **Mobile OTP & phone-param attack checks:**
   - Test **multi-recipient / HPP** (`phone=+91victim&phone=+91temp`, `{"phone": ["+91victim", "+91temp"]}`), **step-skipping** (calling post-OTP endpoints directly), **OTP reuse** across numbers/sessions, **response manipulation**, and **country-code / leading-zero normalization** (`+91...` vs `91...` vs `0...`).
   - **OTP Brute-Force Safeguard** still applies: never brute-force codes `> 4` digits.

## 3. Token & Authorization Testing

- **JWT inspection**: Run `inspect_auth_token` on every captured JWT. Check for `alg: none`, `HS256` weak secrets, missing `exp`, expired-token acceptance, `kid` path traversal, `jku`/`x5u` SSRF, and client-modifiable role/tenant claims.
- **Cross-role differential testing (`identity_diff`)**: Call `get_auth_session` for two roles (e.g. `user_a` and `user_b` or `admin`) and pass their `identity_diff_actor` objects plus `{"actor": "anon", "strip_auth": true}` into `identity_diff` on captured endpoints.
- **Password reset & account recovery** *(load the `password_reset` skill and use `replay_tamper_suite(..., presets=["password_reset"])`)*: Check `Host`/`X-Forwarded-Host`/`Origin`/`Referer` poisoning, JSON array / HPP / delimiter / SMTP injection (`email=["victim","attacker"]`), token leakage or predictability, non-expiring/reusable tokens, cross-account token IDOR, and normalization collisions (`+alias`, case, Unicode).
- **Session lifecycle**: Verify whether tokens/cookies are rotated on login, invalidated on logout, and revoked on password change/reset.
