---
name: web_cache_poisoning
description: "Web cache poisoning and web cache deception testing: unkeyed headers/cookies, cache-buster discipline, CDN debug headers, path confusion, and unauthenticated HIT verification."
---

# Web Cache Poisoning & Cache Deception

Test whether shared caches (Cloudflare, Akamai, Fastly, Varnish, CloudFront, Nginx proxy_cache) cache attacker-controlled responses (**Cache Poisoning**) or private authenticated responses (**Cache Deception**).

## 1. Cache Fingerprinting & Safety Discipline

1. **Always use a unique cache-buster** (e.g. `?cb=strix9182` or a unique path segment) when probing cache poisoning so you **never** poison pages served to real users.
2. **Identify caching behavior first:** Run `replay_tamper_suite(request_id=..., presets=["infra_headers"])` and inspect `headers_changed` / `response_headers` for:
   - `CF-Cache-Status` (`HIT`, `MISS`, `DYNAMIC`, `BYPASS`), `X-Cache` (`Hit from cloudfront`), `Age`, `Vary`, `Cache-Control`, `Surrogate-Control`, `X-Cache-Key`.
   - `Fastly-Debug: 1` or `Pragma: akamai-x-cache-on, akamai-x-get-true-cache-key` to reveal cache keys and TTLs.

## 2. Web Cache Poisoning

Look for **unkeyed inputs** that affect the response (scripts, redirects, links, CORS, or error pages) while still hitting the same cache key:
- **Unkeyed headers (`host_spoof` + `infra_headers`):**
  - `X-Forwarded-Host: attacker.invalid`, `X-Host: attacker.invalid`, `Forwarded: host=attacker.invalid` (reflected in `<script src>`, canonical links, or `Location` redirects).
  - `X-Forwarded-Scheme: http` / `X-Forwarded-Proto: http` (cached `301`/`302` redirect loop or downgraded URLs).
  - `X-Original-URL` / `X-Rewrite-URL` (caching a 404/admin response under `/`).
- **Unkeyed cookies & parameters:** Test whether UTM/tracking parameters (`?utm_source=...`) or non-session cookies are stripped from the cache key while still rendered in the page.
- **Fat GET / method override:** Send a `GET` with a body or `X-HTTP-Method-Override: POST` on a cacheable URL.
- **Verification:**
  1. Send the poisoned request **with** `?cb=<unique>` and confirm the payload appears in the response.
  2. Replay the **clean** request (`?cb=<unique>` with **no** poison header and `strip_auth=True`) via `repeat_request` and confirm the poisoned response is served from cache (`Age > 0` / `HIT`).

## 3. Web Cache Deception

Check if a CDN caches dynamic, authenticated endpoints when static-looking suffixes or path-normalization tricks are appended:
1. Pick an authenticated endpoint returning private user data (`/api/me`, `/account/profile`, `/settings`).
2. Append static extensions/delimiters using `repeat_request` (authenticated as `user_a`):
   - `/api/me/nonexistent.css`, `/api/me/test.js`, `/api/me/a.png`
   - Semicolon / encoded delimiters: `/api/me;test.css`, `/api/me%2ftest.js`, `/api/me%3ftest.css`
3. Check if the response still contains `user_a`'s private data **and** cache headers show cacheability (`CF-Cache-Status: MISS` -> `HIT` on second request, `Cache-Control: public`, `Age` increasing).
4. **Verification:** Immediately replay the exact same URL **unauthenticated** (`strip_auth: true`) via `repeat_request`. Only report if the unauthenticated request receives `user_a`'s cached private data!
