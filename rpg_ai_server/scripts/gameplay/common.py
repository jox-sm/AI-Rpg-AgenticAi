"""Shared helpers for gameplay scripts: coercion, grid normalization, seeds.

Pure functions only. Mechanics are never re-implemented here: RNG comes from
`scripts/worldgen/common.py::_seeded_rng`, item data from `utils/items_db.py`,
stat reads from `utils/coerce.py`.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from ...utils.coerce import as_dict, entry_level, entry_name

# One cell of the grid is 200 metres of world distance.
METERS_PER_CELL = 200
VIEW_RADIUS = 2


def text_of(value: Any) -> str:
    """Enum -> its value, anything else -> str."""
    return str(getattr(value, "value", value))


def unknown(value: Any) -> str:
    if value is None or value == "":
        return "unknown"
    return text_of(value)


def item_dicts(items: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for raw in items or []:
        parsed = as_dict(raw)
        if isinstance(parsed, dict):
            out.append(parsed)
        elif parsed is not None:
            out.append({"name": text_of(parsed)})
    return out


def grid_cells(grid_data: Any) -> List[Dict[str, Any]]:
    """Flatten {uuid|'all': [GridCell|dict]} into normalized cell dicts.

    GridCell stores coordinates in `cell`; image-path dicts use x/y keys.
    """
    flattened: Dict[Tuple[int, int], Dict[str, Any]] = {}
    data = grid_data if isinstance(grid_data, dict) else {}
    for cells in data.values():
        for raw in cells or []:
            cell = as_dict(raw)
            if not isinstance(cell, dict):
                continue
            coord = cell.get("cell") or (cell.get("x"), cell.get("y"))
            if not isinstance(coord, (list, tuple)) or len(coord) < 2:
                continue
            x, y = int(coord[0]), int(coord[1])
            normalized = {
                "x": x,
                "y": y,
                "terrain": text_of(cell.get("terrain", "unknown")),
                "entities": cell.get("entities") or [],
                "ores": [text_of(o) for o in (cell.get("ores") or [])],
                "items": cell.get("items") or [],
                "features": cell.get("features") or [],
                "description": str(cell.get("description") or ""),
                "prerequisites": cell.get("prerequisites") or [],
            }
            flattened[(x, y)] = normalized
    return list(flattened.values())


def player_position(game_data: Any) -> Tuple[int, int, int]:
    """(x, y, depth) from the canonical `player_pos`; depth 0 = surface."""
    data = as_dict(game_data) or {}
    pos = data.get("player_pos") if isinstance(data, dict) else None
    if isinstance(pos, dict):
        return int(pos.get("x", 0)), int(pos.get("y", 0)), int(pos.get("depth", 0))
    return 0, 0, 0


def seeded_rng(seed: str):
    """Deterministic RNG shared with worldgen (MD5-seeded, process-stable)."""
    from ..worldgen.common import _seeded_rng
    return _seeded_rng(str(seed))


def hash01(seed: str) -> float:
    return seeded_rng(seed).random()


def game_seed(state: Dict[str, Any]) -> str:
    """Stable per-run seed. turn_id is last: it changes every turn."""
    data = as_dict(state.get("game_data")) or {}
    if isinstance(data, dict):
        for key in ("world_seed", "seed"):
            if data.get(key):
                return str(data[key])
    for key in ("uuid", "turn_id"):
        if state.get(key):
            return str(state[key])
    return ""


def item_field(item: Dict[str, Any], name: str, default: Any = None) -> Any:
    """properties -> top-level field -> items_db by name -> default."""
    props = as_dict(item.get("properties")) or {}
    if isinstance(props, dict) and props.get(name) is not None:
        return props[name]
    if item.get(name) is not None:
        return item[name]
    try:
        from .item_lookup import db_item
        db = db_item(str(item.get("name") or ""))
        if db:
            for key, value in db.items():
                if key.lower().replace(" ", "_") == name.lower():
                    return value
    except Exception:
        pass
    return default


def observer_int(state: Dict[str, Any]) -> int:
    """INT from CharacterStats.skills (SkillType key), top-level skills, else 10."""
    stats = as_dict(state.get("character_stats")) or {}
    if isinstance(stats, dict):
        skills = stats.get("skills") or {}
        if isinstance(skills, dict):
            for key, value in skills.items():
                if text_of(key).lower() == "intelligence":
                    return int(value or 0) or 10
    for entry in state.get("skills") or []:
        if entry_name(entry).lower() == "intelligence":
            return max(1, int(entry_level(entry)))
    return 10
