"""Thin wrappers over the existing status-effect system (no new mechanics)."""
from __future__ import annotations

from typing import Any, Dict

from ..combat.common import STATUS_EFFECTS
from ..combat.status import apply_status_effect, process_status_effects


def _sheet(target: Any) -> Dict[str, Any]:
    return dict(target) if isinstance(target, dict) else {}


def apply_burn(target: Any, intensity: int = 1, duration: int = 3) -> Dict[str, Any]:
    """Register the stock burn status; intensity scales its damage per tick."""
    sheet = _sheet(target)
    statuses = list(sheet.get("statuses") or [])
    base_turns = max(1, int(STATUS_EFFECTS["burn"]["turns"]))
    result = apply_status_effect(
        statuses, "burn", "fire", str(sheet.get("type") or "flesh"),
        1.0, max(1, duration) / base_turns,
    )
    statuses = result.get("statuses") or statuses
    for status in statuses:
        if status.get("name") == "burn":
            status["damage_pct"] = max(
                float(status.get("damage_pct", 0.0)),
                float(STATUS_EFFECTS["burn"].get("damage_pct", 0.1)) * max(1, intensity),
            )
    sheet["statuses"] = statuses
    name = str(sheet.get("name") or "the target")
    applied = bool(result.get("applied"))
    text = (f"The bottle shatters — {name} is burning ({duration} turns)." if applied
            else f"The flame fails to catch on {name}.")
    return {"applied": applied, "statuses": statuses, "turns": duration,
            "text": text, "sheet": sheet}


def tick_effects(target: Any) -> Dict[str, Any]:
    """Advance statuses one turn using the stock processor."""
    sheet = _sheet(target)
    statuses = list(sheet.get("statuses") or [])
    hp = int(sheet.get("hp", sheet.get("health", 0)) or 0)
    max_hp = int(sheet.get("max_hp", sheet.get("max_health", hp)) or hp or 1)
    if not statuses:
        return {"statuses": [], "tick_damage": 0, "new_hp": hp,
                "expired": [], "dead": hp <= 0, "text": ""}
    result = process_status_effects(statuses, max_hp, hp)
    sheet["hp"] = result["new_hp"]
    sheet["statuses"] = result["statuses"]
    parts = []
    if result["tick_damage"]:
        parts.append(f"burning deals {result['tick_damage']} damage")
    if result["tick_heal"]:
        parts.append(f"regeneration restores {result['tick_heal']} HP")
    if result["expired"]:
        parts.append("expired: " + ", ".join(result["expired"]))
    return {**result, "sheet": sheet, "text": "; ".join(parts)}
