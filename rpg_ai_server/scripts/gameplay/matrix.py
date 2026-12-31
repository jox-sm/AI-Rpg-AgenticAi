"""Turn read-script output into an `Extra_desc` matrix block for the web UI."""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

from .common import item_dicts

MATRIX_STYLE = "matrix"


def matrix_block(title: str, headers: Sequence[str],
                 rows: Sequence[Sequence[Any]]) -> Dict[str, Any]:
    return {
        "style": MATRIX_STYLE,
        "title": title,
        "headers": [str(h) for h in headers],
        "rows": [[str(c) for c in row] for row in rows],
    }


def inventory_matrix(items: Any, title: str = "Inventory") -> Dict[str, Any]:
    rows: List[List[Any]] = []
    for index, item in enumerate(item_dicts(items), 1):
        props = item.get("properties") or {}
        props = props if isinstance(props, dict) else {}
        status = []
        if props.get("equipped"):
            status.append("equipped")
        quantity = item.get("quantity", 1)
        if quantity not in (None, 1):
            status.append(f"x{quantity}")
        durability = item.get("durability")
        notes = (f"{durability}/{item.get('max_durability', '?')} dur" if durability is not None
                 else str(item.get("description") or "")[:60])
        rows.append([index, item.get("name") or item.get("item_id") or "?",
                     quantity if quantity is not None else 1,
                     ", ".join(status) or "—", notes or "—"])
    return matrix_block(title, ["#", "Item", "Qty", "Status", "Notes"], rows)


def text_matrix(title: str, text: Any) -> Dict[str, Any]:
    rows: List[List[str]] = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or line.endswith(":"):
            continue
        if line.startswith("- "):
            name, sep, detail = line[2:].partition(" \u2014 ")
            rows.append([name, detail if sep else "—"])
        elif ":" in line:
            left, _, right = line.partition(":")
            rows.append([left.strip(), right.strip() or "—"])
        else:
            rows.append([line, "—"])
    return matrix_block(title, ["Entry", "Detail"], rows)


_MATRIX_TITLES = {
    "read_inventory": "Inventory",
    "inspect_inventory": "Inventory",
    "resources_around": "Resources",
    "dangers_around": "Dangers",
    "mates_and_mobs": "Allies",
    "show_stats": "Stats",
    "trade_value": "Trade",
}


def build_matrix(tool: str, state: Dict[str, Any], text: str) -> Dict[str, Any]:
    """Matrix block for a tool result, or {} when the tool has nothing tabular."""
    if tool in ("read_inventory", "inspect_inventory"):
        return inventory_matrix(state.get("inventory"))
    if tool == "search_inventory":
        return text_matrix("Search results", text)
    title = _MATRIX_TITLES.get(tool)
    return text_matrix(title, text) if title else {}
