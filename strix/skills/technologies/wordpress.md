---
name: wordpress
description: "WordPress, WooCommerce, and third-party plugin/theme security testing: plugin/theme enumeration, admin-ajax/wp-json auth bypasses, nonce/capability checks, SQLi, upload RCE, and xmlrpc."
---

# WordPress, Themes & Third-Party Plugin Security

WordPress core is mature and usually patched; **third-party plugins and themes** (`/wp-content/plugins/`, `/wp-content/themes/`) account for the vast majority of exploitable WordPress vulnerabilities.

## 1. Enumerate Plugins, Themes & Versions

1. **Passive & HTML/JS extraction:** Inspect HTML source, `<link>`, `<script>`, and Caido responses for `/wp-content/plugins/<slug>/`, `/wp-content/themes/<slug>/`, and `?ver=<x.y.z>`.
2. **Version & CVE lookup:** Fetch `/wp-content/plugins/<slug>/readme.txt` and `/wp-content/themes/<slug>/style.css`, run `nuclei` with `-tags wordpress,wp-plugin,wp-theme` scoped to the target, and use `web_search` for known CVEs on the exact detected `<slug>` and version.

## 2. Third-Party Plugin & Theme Testing

Prioritize custom and third-party endpoints over core:
- **`admin-ajax.php` (`wp_ajax_nopriv_*`):**
  - Search JS bundles for `admin-ajax.php` and `action:` names.
  - Test plugin actions **unauthenticated** and as a **subscriber/customer** (`identity_diff` / `replay_tamper_suite` stripping `Cookie` and `_wpnonce`) for missing `current_user_can()` capability checks and missing `check_ajax_referer()` / `wp_verify_nonce()`.
- **Custom REST routes (`/wp-json/<plugin>/v1/*`):**
  - Fetch `/wp-json/` to enumerate all plugin namespaces and routes.
  - Test endpoints where `permission_callback` is `__return_true` or missing role checks, allowing unauthenticated option updates (`users_can_register`, `default_role`), user creation, or arbitrary file read/upload.
- **White-box plugin/theme review (if source is in `/workspace`):**
  - Trace `$_GET` / `$_POST` / `$_REQUEST` / `$_FILES` into `$wpdb->query()` / `$wpdb->get_results()` (missing `$wpdb->prepare()`), `unserialize()`, `include`/`require`, `wp_handle_upload()`, and `update_option()`.
- **WooCommerce & e-commerce plugins:** Test `/wp-json/wc/` routes, cart/checkout price & coupon tampering, and order-ID IDORs.

## 3. Core Exposure & Config Checks

- Check `wp-json/wp/v2/users` and `/?author=1` for recon context only (do **not** file standalone user enumeration as a finding without a chained ATO/auth bypass).
- Check `xmlrpc.php` (`system.listMethods`, `system.multicall`, `pingback.ping` SSRF).
- Probe for `wp-config.php~`, `wp-config.php.bak`, `.user.ini`, and `wp-content/debug.log`.
