"""Inventory mutations: dropping and using items (orchestration only)."""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List

from ...utils.coerce import as_dict, stat_int
from .common import VIEW_RADIUS, item_field, player_position, text_of
from .effects import apply_burn, tick_effects
from .inventory_read import resolve_items


def _patch(state: Dict[str, Any], **fields: Any) -> Dict[str, Any]:
    return {"turn_id": state.get("turn_id", ""), **fields}


def _remove_one(items: List[Dict[str, Any]], target: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    removed = False
    for item in items:
        same = (item is target or
                (item.get("item_id") == target.get("item_id")
                 and item.get("name") == target.get("name")))
        qty = int(item.get("quantity", 1) or 1)
        if same and not removed and qty > 1:
            out.append({**item, "quantity": qty - 1})
            removed = True
        elif same and not removed:
            removed = True
        else:
            out.append(item)
    return out


def _items(state: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [as_dict(i) for i in (state.get("inventory") or [])]


def item_query(text: Any) -> str:
    """'drop the rope from my bag' -> 'the rope'; 'throw bottle at goblin' -> 'bottle'."""
    query = str(text or "").strip()
    query = re.sub(r"(?i)^(please\s+)?(use|throw|drink|break|drop|discard|remove|throw away)\s+", "", query)
    query = re.split(r"(?i)\s+(?:at|on|into)\s+", query)[0]
    query = re.sub(r"(?i)\s+from\s+(?:my\s+)?(?:inventory|bag|pack|backpack|satchel)$", "", query)
    return query.strip(" .!?") or str(text or "")


def drop_from_inventory(state: Dict[str, Any], query: str, *, force: bool = False) -> Dict[str, Any]:
    items = _items(state)
    query = item_query(query)
    matches = resolve_items(items, query)
    if not matches:
        return _patch(state, tool_results=[f'No item matching "{query}" in inventory.'])
    if len(matches) > 1:
        ids = ", ".join(str(m.get("item_id") or m.get("name")) for m in matches)
        return _patch(state, tool_results=[f'More than one item matches "{query}": {ids}. Name one exactly.'])
    target = matches[0]
    props = target.get("properties") or {}
    equipped_weapons = [i for i in items if (i.get("properties") or {}).get("equipped")]
    if (props.get("equipped") and len(equipped_weapons) == 1
            and "equipped" not in str(query).lower() and not force):
        return _patch(state, tool_results=["Refusing to drop your only equipped weapon — name it explicitly to drop it."])
    remaining = _remove_one(items, target)
    weight = float(target.get("weight", 0) or 0) * int(target.get("quantity", 1) or 1)
    stats = as_dict(state.get("character_stats")) or {}
    lines = [f"Dropped {target.get('name', query)}."]
    patch: Dict[str, Any] = {"inventory": remaining}
    if isinstance(stats, dict) and weight:
        stats = dict(stats)
        stats["current_load"] = round(max(0.0, float(stats.get("current_load", 0.0) or 0.0) - weight), 2)
        patch["character_stats"] = stats
        cap = stats.get("carry_capacity", 50)
        lines.append(f"Freed {weight} lbs of carry weight ({stats['current_load']}/{cap} lbs used).")
    patch["tool_results"] = lines
    return _patch(state, **patch)


def _ground_items(cell: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = cell.get("items")
    out: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        for entry in raw:
            parsed = as_dict(entry)
            if isinstance(parsed, dict):
                out.append(parsed)
            elif parsed:
                out.append({"name": str(parsed), "quantity": 1})
    elif isinstance(raw, str) and raw.strip():
        for part in raw.split(","):
            if part.strip():
                out.append({"name": part.strip(), "quantity": 1})
    return out


def _stack(inventory: List[Dict[str, Any]], found: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    merged = list(inventory)
    for item in found:
        key = str(item.get("item_id") or item.get("name"))
        for existing in merged:
            if str(existing.get("item_id") or existing.get("name")) == key:
                existing["quantity"] = int(existing.get("quantity", 1) or 1) + int(item.get("quantity", 1) or 1)
                break
        else:
            merged.append(item)
    return merged


def pick_up_items(state: Dict[str, Any], query: str = "") -> Dict[str, Any]:
    """Move loose ground items from nearby world cells into the inventory."""
    game_data = copy.deepcopy(as_dict(state.get("game_data")) or {})
    if not isinstance(game_data, dict):
        game_data = {}
    x, y, _depth = player_position(game_data)
    needle = str(query or "").lower()
    picked: List[Dict[str, Any]] = []
    grid = game_data.get("grid")
    if isinstance(grid, list):
        for row in grid:
            for cell in row or []:
                if not isinstance(cell, dict) or "x" not in cell:
                    continue
                if abs(int(cell["x"]) - x) + abs(int(cell["y"]) - y) > VIEW_RADIUS:
                    continue
                found = _ground_items(cell)
                if needle:
                    found = [i for i in found if needle in str(i.get("name", "")).lower()]
                if not found:
                    continue
                picked.extend(found)
                cell["items"] = []
                try:
                    from ..worldgen.patches import patch_cell
                    patch_cell(game_data, int(cell["x"]), int(cell["y"]), {"items": []})
                except Exception:
                    pass
    if not picked:
        return _patch(state, tool_results=["No loose items to pick up nearby."])
    inventory = _stack(_items(state), picked)
    names = ", ".join(f"{i.get('name', '?')}" + (f" x{i.get('quantity', 1)}" if int(i.get("quantity", 1) or 1) > 1 else "")
                      for i in picked[:10])
    return _patch(state, inventory=inventory, game_data=game_data,
                  tool_results=[f"Picked up: {names}."])


def _target_sheet(game_data: Dict[str, Any], name: str) -> Dict[str, Any]:
    needle = str(name or "").lower()
    monsters = game_data.get("monsters") or []
    if needle:
        for monster in monsters:
            if isinstance(monster, dict) and needle in str(monster.get("name", "")).lower():
                return monster
    return {"name": name or "the target", "hp": 10, "max_hp": 10, "type": "flesh"}


def use_from_inventory(state: Dict[str, Any], query: str, *, target: str = "") -> Dict[str, Any]:
    items = _items(state)
    query = item_query(query)
    matches = resolve_items(items, query)
    if not matches:
        return _patch(state, tool_results=[f'No item matching "{query}" in inventory.'])
    item = matches[0]
    name = str(item.get("name") or query)
    element = str(item_field(item, "element", "") or "").lower()
    props = item.get("properties") or {}
    haystack = f"{name} {element} {props.get('type', '')}".lower()
    game_data = as_dict(state.get("game_data")) or {}
    game_data = dict(game_data) if isinstance(game_data, dict) else {}
    stats = as_dict(state.get("character_stats")) or {}
    remaining = _remove_one(items, item)
    lines: List[str] = []

    if any(k in haystack for k in ("fire", "flame", "flammable", "gasoline", "oil", "explosive")):
        sheet = _target_sheet(game_data, target or str(state.get("prompt", "")))
        result = apply_burn(sheet, intensity=1, duration=3)
        lines.append(result["text"])
        if result["applied"]:
            lines.append("Next turn it will take burn damage.")
        # Persist the status sheet back into the monster list when it was a real monster.
        monsters = [m for m in (game_data.get("monsters") or []) if isinstance(m, dict)]
        for index, monster in enumerate(monsters):
            if monster.get("name") == sheet.get("name"):
                monsters[index] = {**monster, "statuses": result["statuses"]}
        if monsters:
            game_data["monsters"] = monsters
    elif "heal" in haystack or "potion" in haystack:
        from ..combat.status import apply_status_effect
        statuses = list((stats or {}).get("statuses") or [])
        healed = apply_status_effect(statuses, "regen", "", "flesh", 1.0, 1.0)
        if isinstance(stats, dict):
            stats = {**stats, "statuses": healed.get("statuses", statuses)}
        lines.append(f"You drink {name} — regeneration takes hold.")
    else:
        lines.append(f"You cannot figure out how to use {name}.")
        remaining = items  # nothing consumed when the use fails

    patch: Dict[str, Any] = {"inventory": remaining, "tool_results": lines}
    if stats:
        patch["character_stats"] = stats
    if game_data:
        patch["game_data"] = game_data
    return _patch(state, **patch)
