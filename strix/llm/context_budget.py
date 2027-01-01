"""Model-aware token budgets, resolved from LiteLLM model metadata with a
large configurable fallback for models LiteLLM doesn't map.
"""

from __future__ import annotations

import json
import logging
import time
from functools import lru_cache
from typing import Any
from urllib.parse import urlsplit
from urllib.request import urlopen

from strix.config import load_settings


logger = logging.getLogger(__name__)

_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})


def _is_loopback_api_base(api_base: str | None) -> bool:
    if not api_base:
        return False
    host = urlsplit(api_base).hostname
    return host is not None and (host.lower() in _LOOPBACK_HOSTS or host.endswith(".localhost"))


_SERVER_PROBE_TTL_S = 30.0
_server_probes: dict[tuple[str, str], tuple[float, int]] = {}


def _loaded_context_length(model: str, api_base: str) -> int:
    """The window a loopback LM Studio server actually loaded ``model`` with.

    Returns 0 for other servers or when the model is not loaded.
    """
    key = (model, api_base)
    cached = _server_probes.get(key)
    if cached and time.monotonic() - cached[0] < _SERVER_PROBE_TTL_S:
        return cached[1]
    parts = urlsplit(api_base)
    length = 0
    if parts.scheme in {"http", "https"}:
        names = {model, _lookup_key(model)}
        try:
            url = f"{parts.scheme}://{parts.netloc}/api/v0/models"
            with urlopen(url, timeout=1.0) as response:  # noqa: S310 - loopback http(s) only.
                entries = json.load(response)["data"]
            length = next(
                (int(e.get("loaded_context_length") or 0) for e in entries if e["id"] in names), 0
            )
        except Exception:  # noqa: BLE001 - not LM Studio, or not running.
            logger.debug("no loaded context length from %s", api_base, exc_info=True)
    _server_probes[key] = (time.monotonic(), length)
    return length


def _api_base_for(model: str) -> str | None:
    """The connection ``model`` actually uses: its own, else the shared one."""
    settings = load_settings()
    connection = settings.llm.model_connections.get(model)
    if connection is not None:
        return connection.api_base
    return settings.llm.api_base

# LiteLLM keys models without the routing prefix users type (``openai/``,
# ``litellm/``, ``ollama/`` ...). Strip a leading provider segment on lookup.
_STRIPPABLE_PREFIXES = (
    "openai/",
    "chatgpt/",
    "litellm/",
    "any-llm/",
    "ollama/",
    "ollama_chat/",
)

_DEFAULT_OUTPUT_TOKENS = 8_192


def _lookup_key(model: str) -> str:
    for prefix in _STRIPPABLE_PREFIXES:
        if model.startswith(prefix):
            return model[len(prefix) :]
    return model


def _safe_get_model_info(model: str) -> dict[str, Any] | None:
    try:
        import litellm

        return dict(litellm.get_model_info(model))
    except Exception:  # noqa: BLE001 - unmapped models raise; caller falls back.
        return None


@lru_cache(maxsize=128)
def _model_info(model: str) -> dict[str, int]:
    lookup_key = _lookup_key(model)
    # Provider-qualified ChatGPT lookups may start a synchronous device-login
    # poll. LiteLLM keys the metadata by the underlying model slug.
    candidates = (lookup_key,) if model.startswith("chatgpt/") else (model, lookup_key)
    for candidate in candidates:
        info = _safe_get_model_info(candidate)
        if info is not None:
            return {
                "max_input_tokens": int(
                    info.get("max_input_tokens") or info.get("max_tokens") or 0
                ),
                "max_output_tokens": int(info.get("max_output_tokens") or 0),
            }
    logger.debug("No LiteLLM model info for %r; using configured fallbacks", model)
    return {"max_input_tokens": 0, "max_output_tokens": 0}


def context_window(model: str) -> int:
    """Input token capacity for ``model`` (configured fallback when unmapped).

    For a loopback LM Studio server, the size it loaded the model with wins.

    A model served from a loopback host (LM Studio, Ollama, llama.cpp, ...)
    that LiteLLM has no published size for falls back to
    ``local_fallback_context_tokens`` rather than the much larger hosted-model
    fallback, so Strix doesn't plan around context the local server doesn't
    actually have.
    """
    api_base = _api_base_for(model)
    local = _is_loopback_api_base(api_base)
    if local and api_base and (loaded := _loaded_context_length(model, api_base)):
        return loaded
    resolved = _model_info(model)["max_input_tokens"]
    if resolved:
        return resolved
    context_settings = load_settings().context
    if local:
        return context_settings.local_fallback_context_tokens
    return context_settings.fallback_context_tokens


def output_limit(model: str) -> int:
    """Max output tokens for ``model`` (a conservative default when unmapped)."""
    return _model_info(model)["max_output_tokens"] or _DEFAULT_OUTPUT_TOKENS


def count_tokens(model: str, text: str) -> int:
    """Token count for ``text`` under ``model``.

    Falls back to UTF-8 byte length (a guaranteed upper bound) when LiteLLM
    can't count, so budget checks stay conservative.
    """
    if not text:
        return 0
    try:
        import litellm

        return int(litellm.token_counter(model=_lookup_key(model), text=text))
    except Exception:  # noqa: BLE001 - tokenizer may be unavailable for some models.
        return len(text.encode("utf-8"))
