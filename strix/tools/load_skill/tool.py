"""``load_skill`` — fetch skill reference material into the conversation."""

from __future__ import annotations

from agents import RunContextWrapper, function_tool

from strix.config import load_settings
from strix.llm.lite import skill_output_bytes
from strix.llm.skill_paging import select_sections
from strix.skills import load_skills, validate_requested_skills
from strix.tools.load_skill.router import format_companion_hint, recommend


@function_tool(timeout=5)
async def recommend_skills(
    ctx: RunContextWrapper,
    signal: str,
    already_loaded: list[str] | None = None,
) -> dict[str, object]:
    """Recommend the best primary skills, companion skills, and tools/MCPs for a target signal.

    Use this whenever you discover a new technology, endpoint, error, protocol,
    or hit a dead-end (e.g. ``"wordpress woocommerce upload"``, ``"llm mcp server"``,
    ``"graphql payment coupon"``, ``"activemq 8161"``, ``"stuck"``).

    Args:
        signal: Free-text description of what you just found or got stuck on.
        already_loaded: Skill names already loaded this session, to skip
            recommending again.
    """
    _ = ctx
    return recommend(signal, already_loaded=already_loaded)


@function_tool(timeout=10)
async def load_skill(ctx: RunContextWrapper, skills: list[str]) -> str:
    """Return the markdown body of one or more skills as reference material.

    Use this when you need exact syntax / workflow / payload guidance
    right before acting on a technology that wasn't preloaded for your
    agent. The skill content lands inline as a tool result — no
    permanent prompt change, just in-conversation reference.

    For permanent skill assignment, pass ``skills=[…]`` to
    ``create_agent`` when spawning a specialist child instead.

    Args:
        skills: List of skill names (e.g. ``["xss", "sql_injection"]``).
            Max 5. Names match the bare files under
            ``strix/skills/<category>/<name>.md``.
    """
    requested = list(skills or [])
    err = validate_requested_skills(requested)
    if err:
        return f"load_skill: {err}"
    context = ctx.context if isinstance(ctx.context, dict) else {}
    contents = load_skills(
        requested,
        supports_images=context.get("supports_images", True),
        coverage_tools=context.get("coverage_tools", True),
    )
    if not contents:
        return "load_skill: no content loaded for requested skills."
    sections = [f"## Skill: {name}\n\n{body}" for name, body in contents.items()]
    hint = format_companion_hint(list(contents.keys()))
    return "\n\n---\n\n".join(sections) + (f"\n{hint}" if hint else "")


@function_tool(name_override="load_skill", timeout=10)
async def load_skill_paged(ctx: RunContextWrapper, skill: str, query: str = "") -> str:
    """Load one skill when you need it. It replaces the skill loaded before.

    Args:
        skill: Skill name, such as "xss".
        query: What you are about to do; picks the matching part of a long skill.
    """
    err = validate_requested_skills([skill])
    if err:
        return f"load_skill: {err}"
    context = ctx.context if isinstance(ctx.context, dict) else {}
    contents = load_skills(
        [skill],
        supports_images=context.get("supports_images", True),
        coverage_tools=context.get("coverage_tools", True),
    )
    if not contents:
        return "load_skill: no content loaded for requested skills."
    name, body = next(iter(contents.items()))
    budget = skill_output_bytes(load_settings().context.tool_output_max_bytes)
    hint = format_companion_hint([name])
    return f"## Skill: {name}\n\n{select_sections(body, query, budget - 200)}" + (
        f"\n{hint}" if hint else ""
    )
