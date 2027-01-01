"""Lite profile for small context windows (typically local models).

The full agent sends tens of thousands of tokens of prompt and tool schemas
before any conversation, which cannot fit a 32-64K local model. The lite
profile shrinks that fixed cost and scales the other budgets to the window.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

from strix.config import load_settings
from strix.llm.context_budget import context_window


if TYPE_CHECKING:
    from agents.tool import FunctionTool


LITE_WINDOW_TOKENS = 64_000
# Below this even the lite prompt and tools leave no room to work.
MIN_WINDOW_TOKENS = 12_000

# Built-in tools a lite agent keeps. Tools added by callers are always kept.
LITE_TOOLS = frozenset(
    {
        "create_agent",
        "wait_for_agents",
        "view_agent_graph",
        "recommend_skills",
        "load_skill",
        "create_note",
        "get_note",
        "list_notes",
        "list_reports",
        "list_requests",
        "view_request",
        "repeat_request",
        "identity_diff",
        "add_rewrite_rule",
        "allocate_oob_probe",
        "poll_oob_interactions",
        "get_app_relationship_map",
        "link_app_relation",
        "get_target_graph",
        "record_target_fact",
        "run_dreamer_consolidation",
        "track_subdomains",
        "update_subdomain_status",
        "get_subdomain_tracker",
        "web_search",
        "web_get_contents",
    }
)
LITE_MCP_TOOLS = frozenset({"list_mcps", "search_mcp_tools", "get_mcp_tool_schema", "call_mcp"})

_DESCRIPTION_CHARS = 240
_PARAM_CHARS = 90

# Where the first paragraph of the full description would drop something needed.
_DESCRIPTIONS = {
    "exec_command": (
        "Run a shell command in the sandbox. For long jobs run in the background, redirect "
        "to a file and read it later."
    ),
    "write_stdin": 'Send input to a tty session, or poll it with chars="".',
    "create_vulnerability_report": (
        "File one verified vulnerability with a working PoC. cvss_breakdown keys: "
        "attack_vector(N/A/L/P), attack_complexity(L/H), privileges_required(N/L/H), "
        "user_interaction(N/R), scope(U/C), confidentiality, integrity, availability(N/L/H)."
    ),
}


# Set by ``--litemode``. Held here, not in the environment, so that one run's
# flag is never saved into the user's config file.
_forced_by_flag = False


def force_lite() -> None:
    global _forced_by_flag  # noqa: PLW0603
    _forced_by_flag = True


def is_lite(model: str | None = None) -> bool:
    """``--litemode``, else ``STRIX_LITE_MODE``, else whether the window is small."""
    if _forced_by_flag:
        return True
    settings = load_settings()
    forced = getattr(settings.context, "lite_mode", None)
    if forced is not None:
        return bool(forced)
    model = model or settings.llm.model
    if not model:
        return False
    return context_window(model) <= LITE_WINDOW_TOKENS


def scaled_context(context: Any, model: str | None = None) -> Any:
    """``context`` with budgets scaled to a small window.

    Values the user set explicitly are left alone.
    """
    model = model or load_settings().llm.model
    if not model or not is_lite(model):
        return context
    window = context_window(model)
    output_tokens = max(800, min(2_000, window // 20))
    scaled = {
        "compact_buffer_tokens": window // 5,
        "keep_tokens": window // 6,
        "summary_max_tokens": window // 12,
        "tool_output_max_tokens": output_tokens,
        "tool_output_max_bytes": output_tokens * 4,
        "tool_output_max_lines": 200,
    }
    return context.model_copy(
        update={
            name: min(value, getattr(context, name))
            for name, value in scaled.items()
            if name not in context.model_fields_set
        }
    )


def skill_output_bytes(default: int, model: str | None = None) -> int:
    """Cap for ``load_skill`` results: a skill cut in half is worse than none.

    A quarter of the window in bytes is roughly a sixteenth of it in tokens.
    """
    model = model or load_settings().llm.model
    if not model or not is_lite(model):
        return default
    return min(default, max(8_192, context_window(model) // 4))


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split("\n\n", 1)[0].split())
    sentence = text.split(". ", 1)[0]
    if len(sentence) < len(text):
        text = f"{sentence}."
    return text if len(text) <= limit else text[:limit].rstrip()


def _slim_schema(node: Any) -> Any:
    if isinstance(node, list):
        return [_slim_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    slimmed: dict[str, Any] = {}
    for key, value in node.items():
        # A property may itself be named "title" or "description"; only the
        # string-valued schema annotations are trimmed.
        if key == "title" and isinstance(value, str):
            continue
        if key == "description" and isinstance(value, str):
            slimmed[key] = _clip(value, _PARAM_CHARS)
        else:
            slimmed[key] = _slim_schema(value)
    return slimmed


def slim_tool(tool: FunctionTool) -> FunctionTool:
    """A copy of ``tool`` with short descriptions; behaviour is unchanged."""
    description = _DESCRIPTIONS.get(tool.name) or _clip(tool.description, _DESCRIPTION_CHARS)
    # Neither ``dataclasses.replace`` nor ``copy.copy`` (which calls it): the
    # SDK's shell and image tools are subclasses whose constructors do not take
    # the dataclass fields.
    slimmed = object.__new__(type(tool))
    slimmed.__dict__.update(tool.__dict__)
    slimmed.description = description
    slimmed.params_json_schema = _slim_schema(copy.deepcopy(tool.params_json_schema))
    return slimmed
