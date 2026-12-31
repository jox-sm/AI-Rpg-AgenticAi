"""Vertical movement: dig down / dig up, one block of visibility."""
from __future__ import annotations

import copy
from typing import Any, Dict

from ...utils.coerce import as_dict
from .common import player_position, seeded_rng, text_of
from .pathing import _IMPASSABLE

_TERRAIN_LABEL = {"cave": "tunnel", "dungeon": "stone", "mountains": "rock",
                  "volcano": "volcanic rock", "ocean": "water", "river": "water"}


def _world_cell(game_data: Dict[str, Any], x: int, y: int) -> Dict[str, Any]:
    try:
        from ..worldgen.world import get_world_cell
        cell = get_world_cell(game_data, x, y)
        if isinstance(cell, dict):
            return cell
    except Exception:
        pass
    return {}


def _found(seed: str) -> str:
    roll = seeded_rng(seed).random()
    if roll < 0.60:
        return "soil"
    if roll < 0.85:
        return "stone"
    if roll < 0.95:
        return "a mineral vein"
    return "a hidden creature stirs in the dark"


def dig_in(state: Dict[str, Any], *, direction: str = "down") -> Dict[str, Any]:
    """Dig one block down or up from the player's cell (visibility stays 1)."""
    game_data = copy.deepcopy(as_dict(state.get("game_data")) or {})
    if not isinstance(game_data, dict):
        game_data = {}
    x, y, depth = player_position(game_data)
    cell = _world_cell(game_data, x, y)
    terrain = text_of(cell.get("terrain", "unknown")).lower()
    turn_id = state.get("turn_id", "")

    if terrain in _IMPASSABLE or terrain in ("volcano", "mountains"):
        return {"tool_results": [f"Cannot dig here: {terrain} is impassable."],
                "turn_id": turn_id}

    pos = game_data.get("player_pos") if isinstance(game_data.get("player_pos"), dict) else {}
    pos = {"x": x, "y": y, "depth": depth, **pos}
    seed = f"dig:{x}:{y}:{depth}:{direction}"
    game_data.setdefault("cell_visibility", 1)

    if direction == "up":
        if depth <= 0:
            return {"tool_results": ["You dig up toward the sky — nothing but open air."],
                    "turn_id": turn_id}
        pos["depth"] = depth - 1
        text = f"You dig upward toward the surface — {_found(seed)}."
        if pos["depth"] == 0 and game_data.get("dig_origin_terrain"):
            game_data.pop("dig_origin_terrain", None)
    else:
        if depth == 0:
            game_data.setdefault("dig_origin_terrain", text_of(cell.get("terrain", "plains")))
        pos["depth"] = depth + 1
        text = (f"You dig down into the ground — {_found(seed)}." if depth == 0
                else f"You tunnel deeper — {_found(seed)}.")

    game_data["player_pos"] = pos
    try:
        from ..worldgen.patches import patch_cell
        patch_cell(game_data, x, y, {
            "explored": True,
            "description": (str(cell.get("description") or "")[:160] + " | dug").strip(" |"),
        })
    except Exception:
        pass
    return {"game_data": game_data,
            "tool_results": [text, "You can see one block up and down."],
            "turn_id": turn_id}


def dig_up(state: Dict[str, Any]) -> Dict[str, Any]:
    return dig_in(state, direction="up")
