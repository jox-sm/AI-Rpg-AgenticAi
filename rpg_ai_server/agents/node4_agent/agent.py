from __future__ import annotations

from typing import Any, Dict, List

from ...config.settings import settings
from ...scripts.gameplay import build_matrix
from ...utils.coerce import as_dict
from ...utils.logger import logger
from ...utils.openrouter_client import chat_json
from ..node4_parallel import node4_parallel
from .tools import DIG_TOOLS, QUERY_TARGET_TOOL, TOOL_SPECS, run_tool

_TOOL_LINES = "\n".join(f"- {name}: {desc}" for name, desc in TOOL_SPECS.items())

_AGENT_SYSTEM = f"""You are the mechanics dispatcher of a D&D game. Pick the ONE tool that best serves the player's current instruction.
Return strict JSON only: {{"tool":"name","reason":"short why"}}

Tools:
{_TOOL_LINES}

Never invent a tool name. Prefer 'none' over guessing."""

_MAX_CALLS = 3


def _intent(state: Dict[str, Any]) -> str:
    report = as_dict(state.get("decision_report")) or {}
    return str(report.get("intent", "")).lower() if isinstance(report, dict) else ""


def _query_target(state: Dict[str, Any]) -> str:
    report = as_dict(state.get("decision_report")) or {}
    return str(report.get("query_target", "") or "").lower() if isinstance(report, dict) else ""


def _merge(base: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(base)
    for key, value in (patch or {}).items():
        if key == "tool_results":
            merged[key] = list(merged.get(key) or []) + list(value or [])
        elif key not in merged:
            merged[key] = value
    return merged


async def _choose_tool(state: Dict[str, Any], history: List[str]) -> str:
    try:
        parsed = await chat_json(
            model=settings.models.classifier_model,
            system=_AGENT_SYSTEM,
            payload={
                "prompt": str(state.get("prompt", ""))[:500],
                "intent": _intent(state),
                "available_tools": list(TOOL_SPECS),
                "previous_results": history[-2:],
            },
            temperature=0.0,
            max_tokens=256,
            timeout=20.0,
            slot="classifier",
        )
    except Exception as e:
        logger.warning(f"[Node4-agent] tool choice failed, stopping: {e}")
        return "none"
    tool = str(parsed.get("tool", "none")).lower()
    return tool if tool in TOOL_SPECS else "none"


async def node4_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    """Bounded tool-using agent in front of the mechanics fan-out."""
    turn_id = state.get("turn_id", "")
    intent = _intent(state)
    report = as_dict(state.get("decision_report")) or {}
    target = report.get("target", "") if isinstance(report, dict) else ""

    if intent in ("attack", "flee"):
        return await node4_parallel(state)

    if intent == "query":
        tool = QUERY_TARGET_TOOL.get(_query_target(state), "read_inventory")
        result = await run_tool(tool, state, {"query": state.get("prompt"), "target": target})
        return {**result["patch"], "tool_results": [result["text"]],
                "direct_answer_text": result["text"],
                "Extra_desc": build_matrix(tool, state, result["text"]),
                "turn_id": turn_id}

    if intent == "dig":
        tool = DIG_TOOLS.get(_query_target(state),
                             "dig_up" if "up" in str(state.get("prompt", "")).lower() else "dig_in")
        result = await run_tool(tool, state)
        return {**result["patch"], "turn_id": turn_id}

    if intent == "use":
        result = await run_tool("use_from_inventory", state,
                                {"query": state.get("prompt"), "target": target})
        return {**result["patch"], "tool_results": [result["text"]], "turn_id": turn_id}

    if intent == "pickup":
        result = await run_tool("pick_up_items", state, {"query": ""})
        return {**result["patch"], "tool_results": [result["text"]], "turn_id": turn_id}

    history: List[str] = []
    patches: Dict[str, Any] = {}
    ran_mechanics = False
    for _ in range(min(_MAX_CALLS, settings.app.max_tool_calls)):
        tool = await _choose_tool(state, history)
        if tool == "none":
            break
        if tool == "mechanics":
            ran_mechanics = True
            patches = _merge(patches, await node4_parallel(state))
            break
        result = await run_tool(tool, state)
        history.append(f"{tool}: {result['text']}")
        patches = _merge(patches, result["patch"])
    if not ran_mechanics:
        # Contract: mechanics (dice, movement, world expansion) runs every
        # non-query turn; agent tools only add information on top of it.
        patches = _merge(patches, await node4_parallel(state))
    return {**patches, "tool_results": history + list(patches.get("tool_results") or []),
            "turn_id": turn_id}
