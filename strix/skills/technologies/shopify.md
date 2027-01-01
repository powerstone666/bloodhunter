---
name: shopify
description: "Shopify, Shopify App Proxy, headless storefront, and third-party theme/app security testing: HMAC verification bypasses, leaked shpat_ tokens, Liquid XSS/SSTI, and app-level IDOR/race conditions."
---

# Shopify, Themes & Third-Party App Security

Shopify's core hosted checkout is heavily hardened; real-world vulnerabilities live in **third-party Shopify apps**, **custom App Proxies**, **custom Liquid themes**, and **headless storefronts**.

## 1. Recon: Separate Core from Third-Party Apps

- **Detect third-party apps & proxies:** Inspect HTML, JS bundles, and Caido traffic for:
  - App Proxy paths: `/apps/<app-slug>/*`, `/tools/<app-slug>/*`, `/a/<app-slug>/*`, `/community/<app-slug>/*`
  - External app API hosts embedded in theme JS (upsell, loyalty, reviews, customizer, subscription, B2B/wholesale portals)
  - Headless storefronts (Hydrogen / Next.js) calling Storefront GraphQL or custom BFF APIs.
- **Token leaks:** Search theme assets and JS bundles for `shpat_` (Admin API), `shpca_` (custom app), `shppa_` (private app), `X-Shopify-Access-Token`, or Storefront tokens with overly broad scopes.

## 2. Third-Party App Proxy & Webhook Bypasses

- **App Proxy signature bypass:** Shopify signs App Proxy requests with `signature` (HMAC-SHA256) and passes `shop` and `logged_in_customer_id`. Test with `repeat_request` / `replay_tamper_suite`:
  - Remove `signature` / `hmac` (`remove_params: ["signature", "hmac"]`) — does the app backend still process the request?
  - Change `logged_in_customer_id` or `shop` (`params: {"logged_in_customer_id": "<other_id>"}`) while keeping/omitting `signature` (IDOR/impersonation).
- **Webhook HMAC bypass:** On custom webhook receivers (`/webhooks/shopify/*`), replay with `X-Shopify-Hmac-Sha256` stripped or invalid (`replay_tamper_suite` / `repeat_request`) to check if forged `orders/paid` or `customers/update` events are accepted.

## 3. Themes, Liquid & Storefront Logic

- **Theme / Liquid XSS & SSTI:** Test custom search (`?q=`), cart attributes/notes (`/cart/add.js`, `/cart/update.js`), customer profile fields, and product-customizer inputs for unescaped Liquid output (`{{ ... }}` missing `| escape`) or stored XSS in admin/order views.
- **Third-party discount / upsell / loyalty apps:** Test negative quantities, price/variant-ID tampering, gift-card/coupon stacking, and concurrent redemption (`race_conditions`).
- **Headless Storefront GraphQL:** Load `graphql` to check introspection, `customerAccessToken` reuse, and BFF-to-Admin-API confused-deputy flaws.
