"""Tests for the CDP live-browser handoff endpoints in Strix's viewer."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import httpx

from strix.interface.viewer.server import serve


if TYPE_CHECKING:
    from pathlib import Path


def test_live_browser_page_frame_and_input_endpoints(tmp_path: Path) -> None:
    run_dir = tmp_path / "run_1"
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(json.dumps({"run_name": "run_1"}), encoding="utf-8")

    dispatched: list[dict[str, Any]] = []

    def fake_frame() -> dict[str, Any]:
        return {
            "available": True,
            "url": "https://example.com/login",
            "title": "Login",
            "image_base64": "aGk=",
        }

    def fake_input(payload: dict[str, Any]) -> dict[str, Any]:
        dispatched.append(payload)
        return {"success": True, "type": payload.get("type")}

    server, base_url, token = serve(
        run_dir,
        open_browser=False,
        browser_frame=fake_frame,
        browser_input=fake_input,
    )
    try:
        with httpx.Client(trust_env=False, timeout=5.0) as client:
            # Unauthenticated access is blocked.
            assert client.get(f"{base_url}/live-browser").status_code == 403
            assert client.get(f"{base_url}/api/browser/frame").status_code == 403

            # Bootstrap session via token on /live-browser.
            page = client.get(f"{base_url}/live-browser", params={"token": token})
            assert page.status_code == 200
            assert "Live Browser Handoff" in page.text

            frame = client.get(f"{base_url}/api/browser/frame")
            assert frame.status_code == 200
            assert frame.json()["url"] == "https://example.com/login"

            res = client.post(
                f"{base_url}/api/browser/input",
                json={"type": "click", "x": 120, "y": 240},
            )
            assert res.status_code == 200
            assert dispatched == [{"type": "click", "x": 120, "y": 240}]
    finally:
        server.shutdown()
        server.server_close()
