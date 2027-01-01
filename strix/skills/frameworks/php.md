---
name: php
description: "PHP application and framework security testing: type juggling, unserialize()/phar:// POP chains, stream wrappers (php://filter), variable overrides, file uploads, and exposed config/debug files."
---

# PHP Application Security

Use this skill for custom PHP applications and PHP frameworks (Laravel, Symfony, CodeIgniter, WordPress/Magento/Drupal backends).

## 1. Recon & Exposed Artifacts

- Probe for `phpinfo.php`, `info.php`, `composer.json`, `composer.lock`, `.user.ini`, `.htaccess`, `.env`, `/_profiler` (Symfony), `/_ignition/execute-solution` (Laravel), and `/vendor/`.
- Run `osv-scanner` / `dependency_cve_scanning` against `composer.lock` when source is available.

## 2. High-Signal PHP Vulnerability Classes

- **Type juggling & loose comparison:**
  - Look for `==` / `!=` instead of `===` / `!==`, `in_array($x, $list)` without strict `true`, and `strcmp()` / `strlen()` assumptions.
  - Test JSON boolean/integer/array payloads (`{"password": true}`, `{"token": 0}`, `password[]=x`), and `0e...` magic-hash collisions where MD5/SHA1 is compared with `==`.
- **Deserialization & `phar://` POP chains:**
  - Trace `unserialize()` on cookies, session data, or parameters; check for gadget chains (`Guzzle`, `Monolog`, `Laravel`, `Symfony`) and `phar://` triggers inside `file_exists()`, `is_dir()`, `filesize()`, or `getimagesize()` on uploaded files.
- **Stream wrappers & LFI (`path_traversal_lfi_rfi`):**
  - Test `php://filter/convert.base64-encode/resource=index.php` (source disclosure), `php://input`, `data://text/plain,...`, and `expect://` on dynamic `include` / `require` / `file_get_contents` sinks.
- **Variable override & dynamic execution:**
  - Flag `extract($_GET)` / `extract($_POST)` without `EXTR_SKIP`, `parse_str()` without a target array, `$$var`, `eval()`, `assert()`, `call_user_func()` with user-controlled callbacks, and `preg_replace('/.../e')`.
- **File upload bypasses:**
  - Test `.phtml`, `.php5`, `.phar`, `.htaccess` / `.user.ini` (`auto_prepend_file`), and polyglot images (`insecure_file_uploads`).
