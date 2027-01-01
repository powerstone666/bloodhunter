"""Agent tools for allocating and polling passive OOB callback probes."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from agents import RunContextWrapper, function_tool

from strix.tools.nullish import clean_optional
from strix.tools.oob.server import (
    ENV_OOB_DNS_ADDR,
    ENV_OOB_DNS_DOMAIN,
    ENV_OOB_HTTP_ADDR,
    ENV_OOB_PUBLIC_BASE_URL,
    OOB_REGISTRY_CONTEXT_KEY,
    OobRegistry,
)


def _registry_from_ctx(ctx: RunContextWrapper) -> OobRegistry | None:
    context = ctx.context if isinstance(ctx.context, dict) else {}
    registry = context.get(OOB_REGISTRY_CONTEXT_KEY)
    return registry if isinstance(registry, OobRegistry) else None


_OOB_UNCONFIGURED_MSG = (
    f"OOB callback listener is not enabled for this run. Set {ENV_OOB_HTTP_ADDR} + "
    f"{ENV_OOB_PUBLIC_BASE_URL} (for HTTP) and/or {ENV_OOB_DNS_ADDR} + {ENV_OOB_DNS_DOMAIN} "
    "(for DNS) to enable built-in passive OOB callback tracking."
)


@function_tool
def allocate_oob_probe(
    ctx: RunContextWrapper,
    label: str,
    origin_url: str | None = None,
    origin_method: str | None = None,
) -> dict[str, Any]:
    """Allocate a unique, run-scoped passive OOB HTTP callback URL for blind verification.

    Use the returned ``callback_url`` in blind SSRF, XXE, blind RCE, or async
    injection tests, then call ``poll_oob_interactions`` to check whether the
    target made an outbound HTTP request to it.

    Args:
        label: Short descriptive label for this probe (e.g. "ssrf-avatar-url").
        origin_url: Optional target URL where the probe is being tested.
        origin_method: Optional HTTP method used on the target endpoint.
    """
    registry = _registry_from_ctx(ctx)
    if registry is None:
        return {"enabled": False, "error": _OOB_UNCONFIGURED_MSG}
    probe = registry.allocate_probe(
        label,
        origin_url=clean_optional(origin_url),
        origin_method=clean_optional(origin_method),
    )
    return {"enabled": True, **asdict(probe)}


@function_tool
def poll_oob_interactions(
    ctx: RunContextWrapper,
    token: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Poll recorded passive HTTP callbacks received by the run's OOB listener.

    Args:
        token: Optional ``oob_...`` token from ``allocate_oob_probe`` to filter by.
        limit: Maximum number of recent interactions to return (1-256, default 50).
    """
    registry = _registry_from_ctx(ctx)
    if registry is None:
        return {"enabled": False, "error": _OOB_UNCONFIGURED_MSG, "interactions": []}
    interactions = registry.poll_interactions(token=clean_optional(token), limit=limit)
    return {
        "enabled": True,
        "count": len(interactions),
        "interactions": interactions,
    }


@function_tool
def list_oob_probes(ctx: RunContextWrapper) -> dict[str, Any]:
    """List all OOB callback probes allocated during this run and their hit counts.

    Args:
        ctx: Run context wrapper.
    """
    registry = _registry_from_ctx(ctx)
    if registry is None:
        return {"enabled": False, "error": _OOB_UNCONFIGURED_MSG, "probes": []}
    probes = registry.list_probes()
    return {"enabled": True, "count": len(probes), "probes": probes}
