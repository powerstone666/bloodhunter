"""Live CDP browser handoff bridge for Strix's web viewer.

Allows an operator to view a live screenshot of the running browser over Chrome
DevTools Protocol (CDP), click/type/scroll/navigate to solve CAPTCHAs, 2FA, or
SSO logins, and hand control back to the agent with the authenticated session
intact.
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any
from urllib.parse import urlsplit

import httpx
import websockets


ENV_BROWSER_CDP_URL = "STRIX_BROWSER_CDP_URL"

_ALLOWED_KEYS = {
    "Enter": ("\r", 13),
    "Backspace": ("", 8),
    "Tab": ("\t", 9),
    "Escape": ("", 27),
}


class LiveBrowserBridge:
    """Synchronous wrapper around CDP HTTP/WebSocket calls for the viewer server."""

    def __init__(self, cdp_url: str) -> None:
        self._cdp_url = cdp_url.rstrip("/")

    @classmethod
    def from_env(cls) -> LiveBrowserBridge | None:
        raw = os.environ.get(ENV_BROWSER_CDP_URL, "").strip()
        return cls(raw) if raw else None

    def _active_page_ws(self) -> tuple[str, str, str]:
        with httpx.Client(trust_env=False, timeout=5.0) as client:
            resp = client.get(f"{self._cdp_url}/json/list")
            resp.raise_for_status()
            targets = resp.json()
        for target in targets:
            if target.get("type") == "page" and target.get("webSocketDebuggerUrl"):
                return (
                    str(target["webSocketDebuggerUrl"]),
                    str(target.get("url") or ""),
                    str(target.get("title") or ""),
                )
        raise RuntimeError("No active CDP page target found")

    async def _cdp_call(
        self, ws_url: str, commands: list[tuple[str, dict[str, Any]]]
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        async with websockets.connect(ws_url, max_size=16 * 1024 * 1024) as ws:
            for msg_id, (method, params) in enumerate(commands, start=1):
                await ws.send(json.dumps({"id": msg_id, "method": method, "params": params}))
                while True:
                    raw = await ws.recv()
                    data = json.loads(raw)
                    if data.get("id") == msg_id:
                        if "error" in data:
                            raise RuntimeError(f"CDP {method} failed: {data['error']}")
                        results.append(data.get("result") or {})
                        break
        return results

    def capture_frame(self) -> dict[str, Any]:
        """Capture a live PNG screenshot and current URL/title from CDP."""
        ws_url, url, title = self._active_page_ws()
        results = asyncio.run(
            self._cdp_call(ws_url, [("Page.captureScreenshot", {"format": "png"})])
        )
        image_b64 = str(results[0].get("data") or "")
        return {
            "available": True,
            "url": url,
            "title": title,
            "image_base64": image_b64,
        }

    def dispatch_input(self, action: dict[str, Any]) -> dict[str, Any]:
        """Dispatch a click, text input, key press, scroll, or navigation to CDP."""
        kind = str(action.get("type") or "").strip().lower()
        ws_url, _, _ = self._active_page_ws()
        commands: list[tuple[str, dict[str, Any]]] = []

        if kind == "click":
            x = float(action.get("x", 0))
            y = float(action.get("y", 0))
            commands.extend(
                [
                    (
                        "Input.dispatchMouseEvent",
                        {"type": "mousePressed", "x": x, "y": y, "button": "left", "clickCount": 1},
                    ),
                    (
                        "Input.dispatchMouseEvent",
                        {
                            "type": "mouseReleased",
                            "x": x,
                            "y": y,
                            "button": "left",
                            "clickCount": 1,
                        },
                    ),
                ]
            )
        elif kind == "type":
            text = str(action.get("text") or "")
            if not text:
                return {"success": False, "error": "text is required"}
            commands.append(("Input.insertText", {"text": text}))
        elif kind == "key":
            key_name = str(action.get("key") or "")
            if key_name not in _ALLOWED_KEYS:
                return {"success": False, "error": f"unsupported key: {key_name!r}"}
            char_text, vk = _ALLOWED_KEYS[key_name]
            commands.extend(
                [
                    (
                        "Input.dispatchKeyEvent",
                        {
                            "type": "rawKeyDown",
                            "key": key_name,
                            "text": char_text,
                            "windowsVirtualKeyCode": vk,
                        },
                    ),
                    (
                        "Input.dispatchKeyEvent",
                        {"type": "keyUp", "key": key_name, "windowsVirtualKeyCode": vk},
                    ),
                ]
            )
        elif kind == "scroll":
            dx = float(action.get("delta_x", 0))
            dy = float(action.get("delta_y", 300))
            x = float(action.get("x", 400))
            y = float(action.get("y", 300))
            commands.append(
                (
                    "Input.dispatchMouseEvent",
                    {"type": "mouseWheel", "x": x, "y": y, "deltaX": dx, "deltaY": dy},
                )
            )
        elif kind == "goto":
            url = str(action.get("url") or "").strip()
            parsed = urlsplit(url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                return {"success": False, "error": "goto requires a valid http(s) URL"}
            commands.append(("Page.navigate", {"url": url}))
        else:
            return {"success": False, "error": f"unsupported input type: {kind!r}"}

        asyncio.run(self._cdp_call(ws_url, commands))
        return {"success": True, "type": kind}


def render_live_browser_html() -> str:
    """Return a self-contained interactive live-browser handoff page."""
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Strix Live Browser Handoff</title>
<style>
  body { font-family: system-ui, sans-serif; margin: 0; background: #0f172a; color: #e2e8f0; }
  header {
    display: flex; gap: 8px; align-items: center;
    padding: 10px 14px; background: #1e293b; flex-wrap: wrap;
  }
  input[type=text] {
    background: #0f172a; color: #f8fafc;
    border: 1px solid #334155; border-radius: 6px; padding: 6px 10px;
  }
  button {
    background: #2563eb; color: #fff; border: none;
    border-radius: 6px; padding: 6px 12px; cursor: pointer;
  }
  button.secondary { background: #334155; }
  #meta { font-size: 12px; color: #94a3b8; margin-left: auto; }
  #stage { padding: 12px; display: flex; justify-content: center; }
  #screen {
    max-width: 100%; border: 1px solid #334155;
    border-radius: 8px; cursor: crosshair; background: #020617;
  }
</style>
</head>
<body>
<header>
  <strong>Live Browser Handoff</strong>
  <input id="navUrl" type="text" placeholder="https://..." size="32" />
  <button onclick="sendInput({type:'goto', url: document.getElementById('navUrl').value})">
    Go
  </button>
  <input id="typeText" type="text" placeholder="Type text / 2FA code..." size="24" />
  <button onclick="sendText()">Send Text</button>
  <button class="secondary" onclick="sendInput({type:'key', key:'Enter'})">Enter</button>
  <button class="secondary" onclick="sendInput({type:'key', key:'Backspace'})">Backspace</button>
  <button class="secondary" onclick="sendInput({type:'scroll', delta_y:350})">Scroll Down</button>
  <span id="meta">Connecting...</span>
</header>
<div id="stage">
  <img id="screen" alt="Live browser frame" />
</div>
<script>
const screen = document.getElementById('screen');
const meta = document.getElementById('meta');

async function refresh() {
  try {
    const res = await fetch('/api/browser/frame');
    const data = await res.json();
    if (!data.available) {
      meta.textContent = data.error || 'Live browser unavailable';
      return;
    }
    if (data.image_base64) {
      screen.src = 'data:image/png;base64,' + data.image_base64;
    }
    meta.textContent = (data.title || 'Page') + ' — ' + (data.url || '');
  } catch (e) {
    meta.textContent = 'Frame poll error';
  }
}

async function sendInput(payload) {
  await fetch('/api/browser/input', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  });
  setTimeout(refresh, 150);
}

function sendText() {
  const el = document.getElementById('typeText');
  if (!el.value) return;
  sendInput({type: 'type', text: el.value});
  el.value = '';
}

screen.addEventListener('click', (ev) => {
  if (!screen.naturalWidth) return;
  const rect = screen.getBoundingClientRect();
  const x = Math.round((ev.clientX - rect.left) * (screen.naturalWidth / rect.width));
  const y = Math.round((ev.clientY - rect.top) * (screen.naturalHeight / rect.height));
  sendInput({type: 'click', x, y});
});

refresh();
setInterval(refresh, 800);
</script>
</body>
</html>
"""
