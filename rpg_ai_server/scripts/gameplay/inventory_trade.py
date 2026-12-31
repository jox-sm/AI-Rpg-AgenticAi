"""Item valuation: deterministic, rarity-unstable pricing."""
from __future__ import annotations

from typing import Any, Dict

from ..economy.common import round_half_up
from ...utils.coerce import to_int
from .common import game_seed, hash01, item_field
from .inventory_read import resolve_items

# 29 raw points is a mundane sword; the economy quotes it at 100 coins.
COIN_SCALE = 100 / 29
RARITY_PRICE_MULT = {"common": 1.0, "uncommon": 1.3, "rare": 1.8,
                     "epic": 2.6, "legendary": 4.0, "mythic": 1.6, "s": 1.6}
# The rarer the item, the less anyone can agree on what it is worth.
# Mythic/S is a mystery: it can fetch a fortune or a handful of coins.
RARITY_INSTABILITY = {"common": 0.0, "uncommon": 0.12, "rare": 0.25,
                      "epic": 0.45, "legendary": 0.70, "mythic": 0.95, "s": 0.95}


def _rarity_key(item: Dict[str, Any]) -> str:
    raw = str(item_field(item, "rarity", "common") or "common").strip().lower()
    return raw if raw in RARITY_PRICE_MULT else "common"


def _confidence(instability: float) -> str:
    if instability <= 0.05:
        return "Confidence: a local merchant can name this price."
    if instability <= 0.25:
        return "Confidence: the price is approximate."
    if instability < 0.90:
        return "Confidence: few here recognise this; the price is a rough guess."
    return "Confidence: nobody here knows what this is; the price is a guess."


def trade_value(state: Dict[str, Any], query: str) -> str:
    matches = resolve_items(state.get("inventory"), query)
    if not matches:
        return f'No item matching "{query}" in inventory.'
    item = matches[0]
    rarity = _rarity_key(item)
    level = to_int(item_field(item, "level", 1), 1)
    power = to_int(item_field(item, "power", 0), 0)
    energy = to_int(item_field(item, "energy", 0), 0)
    raw_base = 10 + 4 * level + 3 * power + energy
    display_base = round_half_up(raw_base * COIN_SCALE)
    instability = RARITY_INSTABILITY[rarity]
    item_id = str(item.get("item_id") or item.get("name") or "item")
    u = hash01(f"trade:{item_id}:{rarity}:{game_seed(state)}")
    multiplier = 1 + instability * (2 * u - 1)
    price = max(1, round_half_up(display_base * RARITY_PRICE_MULT[rarity] * multiplier))
    name = str(item.get("name") or item_id)
    return f"{name} — {rarity} — estimated {price} coins.\n{_confidence(instability)}"
