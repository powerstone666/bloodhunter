---
name: rea
description: "Reverse-engineer binaries and application packages (ELF, PE, Mach-O, APK, IPA, HAP, WASM, ZIP/JAR containers, JavaScript bundles, Electron ASARs) through the rea MCP server. Invoke when a task needs static analysis of a compiled or packaged target: embedded secrets, hardcoded endpoints, native library review, string and constant extraction, managed code structure, or deobfuscation."
---

# rea: binary and application reverse engineering

Use the `rea` MCP server when a task needs static analysis of compiled binaries, mobile packages, desktop archives, or bundled/obfuscated JavaScript.

## 1. Discovering and calling rea tools

`rea` tools are exposed through Strix's generic MCP dispatch tools (they do not appear directly in your base tool list):

1. `list_mcps()` — verify the `rea` connection is available and ready.
2. `search_mcp_tools(connection="rea", query="<capability>")` — find the specific tool (for example `open_binary`, `search_strings`, `analyze_javascript_application`, `inspect_android_package`).
3. `get_mcp_tool_schema(connection="rea", tool="<tool>")` — inspect the exact input schema before calling.
4. `call_mcp(connection="rea", tool="<tool>", arguments={...})` — invoke the selected tool.

Use focused tool searches for what you need rather than loading the entire catalog with `describe_mcp`.

## 2. File paths: host vs container

- **In-sandbox mode (`BLOODHUNTER_REA_IN_SANDBOX=1`):** `rea-agents mcp` runs inside the sandbox container via `docker exec -i <container_id> rea-agents mcp`, so container paths (`/workspace/...`, `/tmp/...`, etc.) work directly with zero path translation.
- **Host mode (default):** `rea` runs on the **host** machine, not inside the sandbox container.
  - **Use `/workspace/.artifacts/` for any artifact downloaded inside the sandbox** (e.g., `/workspace/.artifacts/bundle.js` or `/workspace/.artifacts/app.apk`). This directory is an isolated per-run mount (`bloodhunter_runs/<run>/artifacts/`), and `call_mcp(connection="rea", ...)` automatically translates `/workspace/.artifacts/...` paths to the isolated host folder without exposing any other host files.
  - Path arguments outside `/workspace/.artifacts/` are rejected in host mode so container paths (like `/tmp/bundle.js`) can never accidentally hit the host filesystem.

## 3. Session lifecycle

1. **Open or route the target**:
   - For native binaries (ELF, PE, Mach-O): call `open_binary` with `path` and `provider_id: "ghidra"` (if an error lists candidate provider IDs, retry with one of them).
   - For packages, archives, and containers (APK, IPA, HAP, ZIP, JAR, PyInstaller, ASAR): call `open_binary` with `path` (no provider required), then use `inspect_artifact` or family-specific tools (`inspect_android_package`, `inspect_managed_artifact`).
   - For extracted JavaScript/Electron trees or ASARs: use `analyze_javascript_application` (prefer `detail: "summary"` first for large bundles).
2. **Analyze**: run targeted queries such as `search_strings`, `list_strings`, `search_procedures`, `analyze_function`, `project_managed_application_graph`, or `inspect_binary_hardening`.
3. **Close when done**: call `close_binary` before opening another target or finishing the investigation.

## 4. What to use it for — by engagement type (authorized targets only)

### Web App Testing
- **Minified / obfuscated JS bundles & chunks** (Webpack, Vite, Next.js, SPA builds): `analyze_javascript_application` (`detail: "summary"` first), `analyze_web_bundle`, `recover_javascript_sources`, `trace_web_module_imports`, `trace_javascript_semantics`.
- **Find hidden API routes & drift:** `compare_static_and_observed_endpoints` (compares endpoints inside shipped JS against live traffic) and `compare_bundles` / `compare_source_to_bundle` (version diffing).
- **WebAssembly (`.wasm`), Protobuf & embedded data:** `inspect_wasm_artifact`, `compare_wasm_interfaces`, `recover_protobuf_descriptors`, `inspect_sqlite_database`.
- **Embedded secrets & config:** `search_strings` for `key`, `token`, `secret`, `AIza`, `bot`, `http`, `/api/`, internal hosts, and feature flags.
- **Desktop/Electron web wrappers (`app.asar`):** `open_binary` → `inspect_artifact` → `analyze_javascript_application`, plus `inspect_electron_fuses`.

### Android App Testing
- **Static APK / AAB / DEX analysis:** `inspect_android_package`, `decode_android_resources`, `inspect_apk_signature`, `search_android_classes`, `inspect_android_class`, `inspect_android_method`, `trace_android_references`, `project_android_application_graph`.
- **Native `.so` libs & JNI bridges:** `inspect_android_jni_bindings`, then `open_binary` on extracted `.so` libraries for `search_strings` / `procedure_pseudo_code` / `inspect_binary_hardening`.
- **Live device & package inspection (ADB, when a device/emulator is attached):** `list_adb_devices`, `list_adb_packages`, `pull_adb_package`, `inspect_adb_package`, `read_adb_logcat`, `start_adb_activity`, `capture_adb_screen`.
- **Dynamic hooking (Frida, only when authorized):** `list_frida_devices`, `list_frida_processes`, `start_frida_session`, `load_frida_script`.

### iOS, Native Binaries & Other Artifacts
- **iOS (IPA / macOS bundles):** `open_bundle_resources` (`inspect_plist`, `inspect_keyed_archive`), `get_objc_classes`, `analyze_swift_types`, `demangle_swift`, `inspect_macho`.
- **Native binaries & single-file executables:** ELF, PE, Mach-O, Go (`inspect_go_binary`), Rust (`inspect_rust_binary`), PyInstaller, Bun/Deno `--compile`, firmware, and `.pcap` captures.

## 5. Practical notes

- Prefer scoped queries (a single string pattern, `detail: "summary"`, or a specific procedure) over whole-binary deep passes, which can take minutes.
- Large results are retained under `parent_evidence_id` or truncated; narrow your query or page views instead of pulling huge outputs.
- If a call fails with `capability_unavailable`, read the returned message—it typically lists candidate `provider_id` values or the missing host dependency/remediation.
- `rea` performs static analysis only and never executes the target binary.
