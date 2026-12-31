"""Stat sheets whose readability depends on the observer's INT and level."""
from __future__ import annotations

from typing import Any, Dict

from ...utils.coerce import as_dict, stat_int, to_int
from ..economy.common import round_half_up
from .common import observer_int, seeded_rng, text_of

ROWS = ("Level", "HP", "Energy", "Attack", "Defence", "Speed", "STR", "AGI", "DEX")
CLEAR, FUZZY, SCRAMBLED = 0.85, 0.30, 0.0


def reading_accuracy(observer_int: int, observer_level: int, target_level: int) -> float:
    power = 0.6 * observer_int + 0.4 * observer_level
    gap = max(0, target_level - observer_level)
    return max(0.0, min(1.0, 0.65 + 0.05 * power - 0.03 * gap))


def _true_sheet(target: Dict[str, Any]) -> Dict[str, int]:
    level = to_int(target.get("level", 1), 1)
    hp = stat_int(target, "health", target.get("hp", 10) or 10)
    max_hp = stat_int(target, "max_health", target.get("max_hp", hp) or hp)
    mana = stat_int(target, "mana", target.get("energy", 10) or 10)
    max_mana = stat_int(target, "max_mana", target.get("max_energy", mana) or mana)
    return {
        "Level": level,
        "HP": hp, "HP_max": max_hp,
        "Energy": mana, "Energy_max": max_mana,
        "Attack": stat_int(target, "strength", target.get("attack", 10) or 10),
        "Defence": stat_int(target, "dexterity", target.get("defence", 10) or 10),
        "Speed": stat_int(target, "agility", target.get("speed", 10) or 10),
        "STR": stat_int(target, "strength", 10),
        "AGI": stat_int(target, "agility", 10),
        "DEX": stat_int(target, "dexterity", 10),
    }


def _scramble(rng) -> str:
    return "".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(rng.randint(2, 5)))


def perceive_entity(observer: Dict[str, Any], target: Any, turn_id: str = "",
                    *, observer_int: int | None = None,
                    observer_level: int | None = None) -> Dict[str, Any]:
    target_sheet = as_dict(target) or {}
    if not isinstance(target_sheet, dict):
        target_sheet = {"name": text_of(target)}
    obs = as_dict(observer) or {}
    intel = observer_int if observer_int is not None else observer_int_of(obs)
    level = observer_level if observer_level is not None else stat_int(obs, "level", 1)
    truth = _true_sheet(target_sheet)
    accuracy = reading_accuracy(intel, level, truth["Level"])
    rng = seeded_rng(f"perceive:{obs.get('uuid', '?')}:{target_sheet.get('name', 'unknown')}:{turn_id}")
    shown: Dict[str, str] = {}
    for row in ROWS:
        true = truth[row]
        if row in ("HP", "Energy"):
            true = f"{truth[row]}/{truth[row + '_max']}"
        if accuracy >= CLEAR:
            shown[row] = str(true)
        elif accuracy >= FUZZY:
            base = truth[row] if not isinstance(true, str) else truth[row]
            if isinstance(true, str) and "/" in true:
                cur, _, mx = true.partition("/")
                shown[row] = (f"{_noisy(int(cur), accuracy, rng)}/{_noisy(int(mx), accuracy, rng)}")
            else:
                shown[row] = _noisy(int(base), accuracy, rng)
        else:
            shown[row] = _scramble(rng)
    if accuracy >= CLEAR:
        confidence = "Reading is clear."
    elif accuracy >= FUZZY:
        confidence = "Reading is fuzzy."
    else:
        confidence = "The numbers make no sense to you."
    return {"accuracy": round(accuracy, 3), "confidence_line": confidence,
            "shown": shown, "scrambled": accuracy < FUZZY}


def _noisy(value: int, accuracy: float, rng) -> str:
    noise = max(-3.0, min(3.0, rng.gauss(0, 1)))
    return str(max(0, round_half_up(value * (1 + (1 - accuracy) * noise))))


def observer_int_of(state: Dict[str, Any]) -> int:
    return observer_int(state)


def show_stats(state: Dict[str, Any], target: Any = None) -> str:
    name = "your"
    if target is None:
        target_sheet = as_dict(state.get("character_stats")) or {}
        if isinstance(target_sheet, dict) and target_sheet:
            target_sheet = {"name": state.get("player_name", "you"), **target_sheet}
    else:
        target_sheet = as_dict(target) or {}
        if isinstance(target_sheet, dict):
            name = str(target_sheet.get("name") or "target")
    observer_level = stat_int(as_dict(state.get("character_stats")), "level", 1)
    result = perceive_entity(state, target_sheet, str(state.get("turn_id", "")),
                             observer_level=observer_level)
    lines = [f"Reading {name} stats:"]
    for row in ROWS:
        lines.append(f"{row}: {result['shown'][row]}")
    lines.append(result["confidence_line"])
    return "\n".join(lines)
