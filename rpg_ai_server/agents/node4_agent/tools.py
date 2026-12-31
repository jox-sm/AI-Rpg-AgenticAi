from __future__ import annotations

from typing import Any, Dict

from ...scripts.gameplay import (
    dangers_around,
    dig_in,
    dig_up,
    drop_from_inventory,
    mates_and_mobs,
    pick_up_items,
    read_inventory,
    resources_around,
    search_inventory,
    show_stats,
    trade_value,
    use_from_inventory,
)
from ...scripts.gameplay.common import text_of
from ...utils.coerce import as_dict

ToolResult = Dict[str, Any]  # {"text": str, "patch": Dict[str, Any]}

TOOL_SPECS: Dict[str, str] = {
    "mechanics": "Resolve combat, dice, damage, stats, skills, equipping and loot. Use for attacks, fleeing, or any action that changes game state.",
    "discover": "Quick scan of terrain, nearby entities and quests. Use for general exploration.",
    "resources_around": "What resources are around the player: trees, rocks, minerals, water, plants, builds, loot.",
    "dangers_around": "Hostile entities nearby with distance in cells and metres.",
    "mates_and_mobs": "Friendly entities nearby: teammates, NPCs, animals, people.",
    "read_inventory": "List everything the player carries.",
    "search_inventory": "Find a specific item and show its detailed status.",
    "trade_value": "Estimate what an item is worth in coins.",
    "drop_from_inventory": "Drop an item to free carry weight.",
    "pick_up_items": "Pick up loose items from nearby ground cells into the inventory.",
    "use_from_inventory": "Use, throw or drink an item, applying its effect.",
    "dig_in": "Dig one block down into the ground.",
    "dig_up": "Dig one block up toward the surface or sky.",
    "show_stats": "Read the player's or a target's stat sheet, as clearly as the observer can.",
    "inspect_stats": "Legacy self-only stat line.",
    "inspect_inventory": "Legacy inventory dump.",
    "none": "No tool needed — go straight to narration.",
}

# decision_report.query_target -> tool name
QUERY_TARGET_TOOL: Dict[str, str] = {
    "inventory": "read_inventory",
    "search_inventory": "search_inventory",
    "trade_value": "trade_value",
    "resources": "resources_around",
    "dangers": "dangers_around",
    "mates_mobs": "mates_and_mobs",
    "stats": "show_stats",
}

DIG_TOOLS: Dict[str, str] = {"dig_in": "dig_in", "dig_up": "dig_up"}


def discover(state: Dict[str, Any]) -> str:
    lines: list[str] = []
    grid = as_dict(state.get("grid_data")) or {}
    terrains: set[str] = set()
    entities: set[str] = set()
    if isinstance(grid, dict):
        for cells in grid.values():
            for cell in (cells or [])[:20]:
                parsed = as_dict(cell)
                if not isinstance(parsed, dict):
                    continue
                if parsed.get("terrain"):
                    terrains.add(text_of(parsed["terrain"]))
                for entity in parsed.get("entities") or []:
                    value = as_dict(entity)
                    name = value.get("name") if isinstance(value, dict) else value
                    if name:
                        entities.add(text_of(name))
    if terrains:
        lines.append("Terrain: " + ", ".join(sorted(terrains)))
    if entities:
        lines.append("Nearby: " + ", ".join(sorted(entities)))
    game = as_dict(state.get("game_data")) or {}
    if isinstance(game, dict):
        for key in ("location", "current_location", "quest", "objective"):
            if game.get(key):
                lines.append(f"{key}: {text_of(game[key])[:160]}")
    lines.append(f"Carried items: {len(state.get('inventory') or [])}")
    return "\n".join(lines)


def inspect_stats(state: Dict[str, Any]) -> str:
    stats = as_dict(state.get("character_stats")) or {}
    if not isinstance(stats, dict):
        stats = {}
    return (
        f"Level {stats.get('level', 1)} | HP {stats.get('health', 100)}/{stats.get('max_health', 100)} "
        f"| MP {stats.get('mana', 50)}/{stats.get('max_mana', 50)} "
        f"| STR {stats.get('strength', 10)} AGI {stats.get('agility', 10)} DEX {stats.get('dexterity', 10)}"
    )


async def run_tool(tool: str, state: Dict[str, Any], args: Dict[str, Any] | None = None) -> ToolResult:
    """Execute one tool. Never raises: failures come back as text."""
    args = args or {}
    query = str(args.get("query") or state.get("prompt") or "").strip()
    target = args.get("target") or ""
    try:
        if tool == "discover":
            return {"text": discover(state), "patch": {}}
        if tool == "inspect_stats":
            return {"text": inspect_stats(state), "patch": {}}
        if tool == "inspect_inventory":
            return {"text": read_inventory(state.get("inventory"), include_category=False), "patch": {}}
        if tool == "read_inventory":
            return {"text": read_inventory(state.get("inventory")), "patch": {}}
        if tool == "search_inventory":
            return {"text": search_inventory(state, query), "patch": {}}
        if tool == "trade_value":
            return {"text": trade_value(state, query), "patch": {}}
        if tool == "resources_around":
            return {"text": resources_around(state), "patch": {}}
        if tool == "dangers_around":
            return {"text": dangers_around(state), "patch": {}}
        if tool == "mates_and_mobs":
            return {"text": mates_and_mobs(state), "patch": {}}
        if tool == "show_stats":
            sheet = None
            if target:
                for monster in (as_dict(state.get("game_data")) or {}).get("monsters") or []:
                    if isinstance(monster, dict) and str(target).lower() in str(monster.get("name", "")).lower():
                        sheet = monster
                        break
            return {"text": show_stats(state, sheet), "patch": {}}
        if tool in ("drop_from_inventory", "pick_up_items", "use_from_inventory", "dig_in", "dig_up"):
            if tool == "drop_from_inventory":
                patch = drop_from_inventory(state, query, force=bool(args.get("force")))
            elif tool == "pick_up_items":
                patch = pick_up_items(state, query)
            elif tool == "use_from_inventory":
                patch = use_from_inventory(state, query, target=str(target))
            elif tool == "dig_in":
                patch = dig_in(state)
            else:
                patch = dig_up(state)
            text = "\n".join(str(t) for t in patch.get("tool_results", []))
            return {"text": text, "patch": patch}
        return {"text": f"Unknown tool: {tool}", "patch": {}}
    except Exception as e:
        return {"text": f"Tool agent error: {tool} — {e}", "patch": {}}
