---
name: patch_diff
description: "Recover a vulnerability from a vendor security patch: diff patched and unpatched builds, infer the bug class from added guards, and verify with a PoC that reproduces only on the unpatched build."
---

# Patch Diff (N-Day Recovery from Vendor Fixes)

Under an **authorized** engagement, recover the root cause of a vulnerability from the fix that closed it: obtain before/after builds, align symbols, diff the binaries, read the added checks to infer the bug class, and verify with a PoC that fails/crashes on the unpatched build and runs clean on the patched one.

## Boundaries & Authorization

- Diff and test builds only in an authorized lab, engagement scope, or CTF/benchmark range. Never run a recovered PoC against systems you do not own or lack written permission to test.
- Never fabricate diff output or crash evidence. If a required diff toolchain is unavailable, report the gap.

## When to Use

1. **Known CVE, no public PoC**: advisory names the component and bug class, shipping only the fix.
2. **Patch Tuesday / advisory triage**: rank fixes by likely exploitability before deep analysis.
3. **Backport gap**: mainline fix landed, but a distro/LTS/OEM build has not picked it up.
4. **Closed-source security patches**: drivers, engines, or appliances where the binary diff is the only documentation.

## Core Method & Pattern Lookup

1. **Obtain before & after builds** (last unpatched `N-1`, first patched `N`) and record SHA-256 hashes of both.
2. **Align symbols** (Windows PDBs via `symchk`, Linux `vmlinux` + `System.map`/`dbgsym`).
3. **Diff functions**:
   - Use `ghidriff old_build new_build -o out/` (Ghidra headless) or `rea` MCP (`open_binary`, `compare_functions`, `compare_artifacts`) to inspect changed functions.
   - Focus on functions with moderate similarity (**0.50 to 0.95**): identical functions are noise; completely unmatched ones are usually new or renamed.
4. **Read added guards & infer bug class**:

| New guard in patched build | Likely bug class |
|---|---|
| `if (a + b < a)`, `__builtin_add_overflow` | Integer overflow |
| `KeAcquireSpinLock`, `mutex_lock` | Race condition (TOCTOU, double free) |
| `if (idx >= MAX)`, `if (len > buf_size)` | Out-of-bounds read or write |
| `RtlZeroMemory`, `memset(struct, 0, ...)` | Uninitialized memory info leak |
| `InterlockedDecrement` + refcount check | Use-after-free / refcount bug |
| `ProbeForRead` / `ProbeForWrite` | Unvalidated user-mode pointer |
| `SeAccessCheck`, capability check | Missing permission check |
| Removed/tightened IOCTL or route | Attack-surface reduction (check old path) |

5. **Verify the PoC on both builds**:
   - Confirm the PoC triggers the bug on the unpatched build **and** runs clean on the patched build (an untested patched build does not rule out environmental crashes).

## Warnings

- **Attack-surface reduction != root-cause fix**: the underlying flaw may still be reachable via another caller or IOCTL.
- **Compiler churn is noise**: compare builds from the same toolchain/major compiler version.
- **Hardening is not a fix**: CFG/XFG or stack-cookie additions are mitigations, not the vulnerability itself.
