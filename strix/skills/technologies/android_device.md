---
name: android_device
description: "Dynamic ADB testing procedures for an authorized Android target: launch exported activities, services and receivers, deliver deep links and intent extras, query content providers, read logcat, and inspect app storage and shared preferences."
---

# Android Device Procedures (ADB)

Run dynamic verification against an authorized Android target after mapping its static surface (`android_surface`).

## 1. Ground Rules

- **One app, one device**: test only the in-scope package on the authorized device. Do not clear shared logs, uninstall/stop unrelated apps, or reboot the device.
- **Mask sensitive values**: never paste raw tokens, passwords, card numbers, or PII into notes or findings; redact them in command output.
- **State changes only on test data**: use `content insert`/`update`/`delete` and state-changing intents only on test records you created.
- **Controls**: TLS pinning, root detection, emulator detection, and integrity checks are recorded as observed controls unless explicit bypass is authorized in scope.

## 2. Device & Build Prerequisites

Verify device state, SDK level, ABI, and installed APK identity before testing:

```sh
adb devices
adb shell getprop ro.build.version.release
adb shell getprop ro.build.version.sdk
adb shell getprop ro.build.type
adb shell getprop ro.product.cpu.abilist
adb shell id -u
```

Confirm the installed APK matches the analyzed build:

```sh
PKG="<com.example.app>"
adb shell pm path "$PKG"
adb shell dumpsys package "$PKG" | grep -E 'versionName|versionCode|pkgFlags'
adb shell run-as "$PKG" id   # confirms whether debuggable
```

Note caller identity: `uid=2000` (`shell`) reflects external/ADB reachability; `uid=0` (`root`) is privileged and must not be reported as unprivileged `app:external` access.

## 3. Exported Activities, Services & Receivers

Check permission protection levels first:

```sh
adb shell pm list permissions -f | grep -A5 'permission:<permission_name>'
```

Test exported components:

```sh
adb shell am start -W -n "$PKG/<component>"
adb shell am start -W -n "$PKG/<component>" -a <action> \
  --es <key> <string> --ei <key> <int> --ez <key> <true|false>
adb shell dumpsys activity activities | grep -i -m3 resumed
adb shell am startservice -n "$PKG/<service>" --es <key> <value>
adb shell am broadcast -n "$PKG/<receiver>" -a <action> --es <key> <value>
adb logcat -d -b crash -t 20
```

- `Permission Denial: ... not exported from uid` confirms non-exported enforcement.
- An exported activity displaying account data, settings, or debug screens without auth is a finding (record the extras used).

## 4. Deep Links & Intent Extras

Deliver each `<data>` filter (`scheme`, `host`, `path`) once and test parameters that reach WebViews, file paths, redirects, or account actions:

```sh
adb shell "am start -W -a android.intent.action.VIEW \
  -c android.intent.category.BROWSABLE \
  -d '<scheme>://<host>/<path>?<param>=<value>' $PKG"
adb shell pm get-app-links "$PKG"   # Android 12+: check if http/https host is verified
```

For MIME-only filters, send action + type (and `content://` URI if a document is expected):

```sh
adb shell am start -W -n "$PKG/<component>" -a <action> -t '<mime_type>'
```

## 5. Content Providers, Storage & Logging

- **Content providers**: probe exported/grantable URIs for unauthorized data read, SQL injection (`'`), and path traversal (`../`) via `adb shell content query --uri content://<authority>/<path>`.
- **Insecure logging**: capture `adb logcat --pid=$(adb shell pidof -s "$PKG")` while exercising sign-in, core flows, and error paths; search for tokens, credentials, or PII.
- **Insecure storage**: on debuggable builds (`run-as "$PKG"`) or authorized rooted test devices, inspect `/data/data/$PKG/shared_prefs`, `databases`, `files`, and external storage `/sdcard/Android/data/$PKG/`.
- **WebView**: trace whether external intent/deep-link parameters reach `loadUrl` or `addJavascriptInterface` bridges.
