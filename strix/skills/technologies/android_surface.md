---
name: android_surface
description: "Static attack-surface extraction for an Android APK from an authorized target: manifest components (activities, services, receivers, providers), exported flags, intent filters and deep links, permissions, network security config, embedded hosts/URLs/secrets, and native libraries."
---

# Android APK Static Surface Extraction

Extract and map the static attack surface of an Android APK (or split APK bundle `.apks`/`.xapk`/`.apkm`) before running dynamic tests or deep decompilation.

## 1. Static Extraction Tools

Use `rea` MCP tools (when connected) or standard CLI tools (`apktool`, `aapt2`, `unzip`, `jadx`) on the APK:

- **`rea` MCP** (preferred for fast structured analysis):
  - `open_binary(path="<host_path_to_apk>")` -> `inspect_artifact(detail="summary")` for member inventory, native `.so` libraries, and framework detection (Flutter `libapp.so`, React Native Hermes, Cordova/Capacitor `assets/www`, Xamarin, Unity).
  - `inspect_android_package` / `inspect_android_class` / `inspect_android_method` / `search_android_classes` for DEX class & method inspection.
  - `decode_android_resources` for manifest & `res/xml/*` resources.
  - `inspect_apk_signature` for v1/v2/v3/v3.1 signing schemes and debug certificate checks.
  - `project_android_application_graph` for component & entry-point relationships.
  - `search_strings` for embedded hosts, URLs, API keys, and debug flags.

## 2. Attack Surface Checklist

Inspect and record each area from `AndroidManifest.xml` and `res/xml/*`:

- **App flags**: `package`, `versionName`/`versionCode`, `minSdkVersion`/`targetSdkVersion`, `android:debuggable`, `android:allowBackup`, `android:usesCleartextTraffic`, `android:testOnly`, `sharedUserId`, `taskAffinity`, `fullBackupContent`, `dataExtractionRules`.
- **Permissions**: `<uses-permission>` entries and custom `<permission>` declarations with `protectionLevel` (`normal`, `dangerous`, `signature`, `signature|privileged`). Components guarded only by `normal` permissions are reachable by any installed app.
- **Exported components**: `activity`, `activity-alias`, `service`, `receiver`, and `provider` where `android:exported="true"` or an `<intent-filter>` is present on legacy builds without an explicit `exported="false"`. Note `taskAffinity` and `launchMode` for task-hijacking review.
- **Intent filters & deep links**: `actions`, `categories` (`BROWSABLE`), `data` (`scheme`, `host`, `port`, `path*`), `autoVerify` (App Link verification request; confirm actual verification on device with `pm get-app-links <pkg>`).
- **Content providers**: `authorities`, `readPermission`, `writePermission`, `grantUriPermissions`, `<grant-uri-permission>`, `<path-permission>`, and `FileProvider` `<paths>` configs (`root-path` or empty/`. `/` paths are overly broad).
- **Network Security Config**: `cleartextTrafficPermitted`, `trust-anchors` (`user` CA trust in base/domain config or `debug-overrides`), and certificate pins.
- **Hybrid / Native layers**:
  - React Native / Cordova / Capacitor -> inspect JS bundles (`analyze_javascript_application` in `rea`) rather than only DEX.
  - Flutter -> inspect `libapp.so` / `libflutter.so`.
  - Native `.so` libraries -> inspect with `rea` (`provider_id: "ghidra"` or `inspect_native_exports` / `inspect_binary_hardening`).

## 3. High-Signal Code Anchors

Prioritize decompiling classes that call:
- **WebView**: `WebSettings.setJavaScriptEnabled`, `WebView.addJavascriptInterface`, `WebView.loadUrl`, `SslErrorHandler.proceed`.
- **Weak Crypto**: `Cipher.getInstance` (`AES/ECB/...`), `MessageDigest.getInstance` (`MD5`/`SHA-1`), hardcoded IVs/keys.
- **Logging / Storage**: `Log.d`/`Log.v` near auth/token handlers, `MODE_WORLD_READABLE`, `SharedPreferences`, SQLite, external storage writes.
- **Mobile ↔ Web Cross-Correlation**: Extract undocumented backend API hosts, paths, and hardcoded keys (`AIza...`, `x-api-key`, SAS/OAuth tokens) via `rea` (`search_strings` / `analyze_javascript_application`) and test them against the live web/API environment (`ai_gateway_serving`, `information_disclosure`, `identity_diff`).

## 4. Safety & Evidence

- Do not paste raw secret values into reports; reference the source file, class/method, and redacted preview or SHA-256 fingerprint.
- Deep links, content providers, WebViews, logging, and runtime storage checks require device verification (follow `android_device`).
