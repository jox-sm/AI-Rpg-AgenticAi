"""Inventory read scripts: full dump and targeted search."""
from __future__ import annotations

from typing import Any, Dict, List

from .common import item_dicts, item_field, unknown


def resolve_items(inventory: Any, query: str) -> List[Dict[str, Any]]:
    """Exact name/id matches first, then case-insensitive partials (stable order)."""
    items = item_dicts(inventory)
    needle = str(query or "").strip().lower()
    if not needle:
        return items
    exact = [i for i in items
             if str(i.get("name", "")).lower() == needle
             or str(i.get("item_id", "")).lower() == needle]
    if exact:
        return exact
    return [i for i in items
            if needle in str(i.get("name", "")).lower()
            or needle in str(i.get("item_id", "")).lower()]


def _tag(item: Dict[str, Any]) -> str:
    props = item.get("properties") or {}
    tags: List[str] = []
    qty = item.get("quantity", 1)
    if qty not in (None, 1):
        tags.append(f"x{qty}")
    if isinstance(props, dict) and props.get("equipped"):
        tags.append("equipped")
    if item.get("damage"):
        tags.append(f"{item['damage']} dmg")
    dur, mx = item.get("durability"), item.get("max_durability")
    if dur is not None and mx:
        tags.append(f"{dur}/{mx} dur")
    return ", ".join(tags)


def read_inventory(items: Any, *, include_category: bool = True) -> str:
    rows: List[str] = []
    for index, item in enumerate(item_dicts(items), 1):
        name = str(item.get("name") or item.get("item_id") or "Unknown item")
        parts = [p for p in (_tag(item),) if p]
        if include_category and item.get("category"):
            parts.append(str(getattr(item["category"], "value", item["category"])))
        line = f"{index}. {name}"
        if parts:
            line += f" — {', '.join(parts)}"
        desc = str(item.get("description") or "").strip()
        if desc:
            line += f" — {desc[:100]}"
        rows.append(line)
    if not rows:
        return "Inventory is empty."
    label = "item" if len(rows) == 1 else "items"
    return f"Inventory ({len(rows)} {label}):\n" + "\n".join(rows)


def _status_lines(index: int, item: Dict[str, Any]) -> List[str]:
    name = str(item.get("name") or "Unknown item")
    lines = [f"{index}. {name} (id: {unknown(item.get('item_id'))})"]
    summary = (f"category={unknown(item.get('category'))} | quantity={item.get('quantity', 1)}"
               f" | weight={unknown(item.get('weight'))} lbs"
               f" | level={unknown(item_field(item, 'level'))}"
               f" | power={unknown(item_field(item, 'power'))}"
               f" | energy={unknown(item_field(item, 'energy'))}"
               f" | rarity={unknown(item_field(item, 'rarity'))}")
    lines.append("   " + summary)
    lines.append(f"   damage={unknown(item_field(item, 'damage'))}"
                 f" | durability={unknown(item.get('durability'))}/{unknown(item.get('max_durability'))}")
    desc = item.get("description")
    if desc:
        lines.append(f"   description={desc}")
    props = item.get("properties") or {}
    if isinstance(props, dict) and props:
        pairs = ", ".join(f"{k}={str(v).lower() if isinstance(v, bool) else v}" for k, v in props.items())
        lines.append(f"   properties: {pairs}")
    if item.get("stored_in"):
        lines.append(f"   stored_in={item['stored_in']}")
    return lines


def search_inventory(state: Dict[str, Any], query: str) -> str:
    matches = resolve_items(state.get("inventory"), query)
    if not matches:
        return f'No item matching "{query}" in inventory.'
    lines: List[str] = []
    for index, item in enumerate(matches, 1):
        lines.extend(_status_lines(index, item))
    return "\n".join(lines)
