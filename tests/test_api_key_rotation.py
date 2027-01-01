"""Tests for multi-key LLM_API_KEY parsing and rotation on rate limit."""

from __future__ import annotations

import types
from typing import TYPE_CHECKING, Any

import httpx
from agents.retry import ModelRetryAdviceRequest
from openai import RateLimitError

from strix.config import models as config_models
from strix.config.settings import LlmSettings


if TYPE_CHECKING:
    import pytest


def _make_rate_limit_error() -> RateLimitError:
    req = httpx.Request("POST", "https://api.openai.com/v1/responses")
    resp = httpx.Response(status_code=429, request=req)
    return RateLimitError("rate limit exceeded", response=resp, body=None)


def test_llm_settings_parses_comma_separated_and_env_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "key-1, key-2 , key-1")
    monkeypatch.setenv("LLM_API_KEYS", "key-2,key-3")
    settings = LlmSettings()
    assert settings.api_key == "key-1"
    assert settings.api_keys == ["key-1", "key-2", "key-3"]


def test_rotate_api_key_on_rate_limit_cycles_and_updates_inner_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    applied_openai_keys: list[str] = []
    monkeypatch.setattr(
        config_models,
        "set_default_openai_key",
        lambda key, use_for_tracing=False: applied_openai_keys.append(key),  # noqa: ARG005
    )
    monkeypatch.setattr(
        config_models,
        "_configure_litellm_default",
        lambda *_args, **_kwargs: None,
    )

    config_models.configure_api_key_pool(["k1", "k2", "k3"])
    inner: Any = types.SimpleNamespace(
        api_key="k1",
        _client=types.SimpleNamespace(api_key="k1"),
        get_retry_advice=lambda _req: None,
    )
    wrapped = config_models._TurnGuardModel(inner, max_tool_calls_per_turn=5)

    req = ModelRetryAdviceRequest(
        error=_make_rate_limit_error(),
        attempt=1,
        stream=False,
    )
    advice1 = wrapped.get_retry_advice(req)
    assert advice1 is not None
    assert advice1.suggested is True
    assert inner.api_key == "k2"
    assert inner._client.api_key == "k2"

    advice2 = wrapped.get_retry_advice(req)
    assert advice2 is not None
    assert inner.api_key == "k3"
    assert applied_openai_keys == ["k2", "k3"]
