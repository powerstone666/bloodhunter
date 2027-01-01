"""Tests for the auth session store and token inspection tools."""

from __future__ import annotations

import base64
import json
import time
from typing import TYPE_CHECKING

import pytest

from strix.agents.factory import _BASE_TOOLS
from strix.tools.auth import tools as auth_tools
from strix.tools.auth.tools import (
    _clear_session_impl,
    _get_session_impl,
    _inspect_token_impl,
    _list_sessions_impl,
    _save_session_impl,
    clear_auth_session,
    get_auth_session,
    hydrate_auth_sessions_from_disk,
    inspect_auth_token,
    list_auth_sessions,
    save_auth_session,
)


if TYPE_CHECKING:
    from pathlib import Path


def _b64url(data: dict[str, object]) -> str:
    raw = json.dumps(data, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _make_jwt(header: dict[str, object], payload: dict[str, object], sig: str = "sig") -> str:
    return f"{_b64url(header)}.{_b64url(payload)}.{sig}"


@pytest.fixture(autouse=True)
def _empty_auth_store() -> None:
    auth_tools._SESSIONS.clear()
    auth_tools._store_path = None


def test_tools_are_registered() -> None:
    for tool in (
        save_auth_session,
        get_auth_session,
        list_auth_sessions,
        clear_auth_session,
        inspect_auth_token,
    ):
        assert tool in _BASE_TOOLS


def test_save_get_list_and_clear_auth_session(tmp_path: Path) -> None:
    hydrate_auth_sessions_from_disk(tmp_path)
    token = _make_jwt(
        {"alg": "HS256", "typ": "JWT"},
        {"sub": "user-123", "role": "member", "exp": int(time.time()) + 3600},
    )

    saved = _save_session_impl(
        actor="user_a",
        target="https://app.example.com",
        bearer_token=f"Bearer {token}",
        cookies={"sid": "abc"},
        role="member",
        username="arjun.mehta92@mail.tm",
        agent_name="root",
    )
    assert saved["success"] is True
    assert saved["has_bearer_token"] is True
    assert "Authorization" in saved["header_names"]

    listed = _list_sessions_impl()
    assert listed["count"] == 1
    assert listed["sessions"][0]["actor"] == "user_a"
    assert listed["sessions"][0]["is_expired"] is False
    assert "bearer_token" not in listed["sessions"][0]

    fetched = _get_session_impl("user_a")
    assert fetched["found"] is True
    assert fetched["headers"]["Authorization"] == f"Bearer {token}"
    assert fetched["identity_diff_actor"] == {
        "actor": "user_a",
        "headers": {"Authorization": f"Bearer {token}"},
        "cookies": {"sid": "abc"},
    }

    # Survives disk hydration (resume)
    auth_tools._SESSIONS.clear()
    hydrate_auth_sessions_from_disk(tmp_path)
    assert _get_session_impl("user_a")["found"] is True

    cleared = _clear_session_impl("user_a")
    assert cleared["removed"] is True
    assert _get_session_impl("user_a")["found"] is False


def test_save_session_requires_actor_and_credentials() -> None:
    assert _save_session_impl(actor="", bearer_token="tok")["success"] is False  # noqa: S106
    assert _save_session_impl(actor="user_a")["success"] is False


def test_inspect_auth_token_jwt_and_opaque() -> None:
    token = _make_jwt(
        {"alg": "none", "kid": "../../etc/passwd", "jku": "https://evil.test/jwks.json"},
        {"sub": "42", "role": "admin", "exp": int(time.time()) - 10},
        sig="",
    )
    res = _inspect_token_impl(f"Bearer {token}")
    assert res["success"] is True
    assert res["format"] == "jwt"
    assert res["is_expired"] is True
    assert res["role_or_scope_claims"] == {"role": "admin"}
    assert any("none" in obs for obs in res["observations"])
    assert any("kid" in obs for obs in res["observations"])
    assert any("jku" in obs for obs in res["observations"])

    opaque = _inspect_token_impl("opaque-session-token-123")
    assert opaque["success"] is True
    assert opaque["format"] == "opaque"
