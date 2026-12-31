"""Thin, defensive access to the bundled item database."""
from __future__ import annotations

from typing import Any, Dict, Optional

_cache: Dict[str, Any] = {}


def _db():
    if "db" in _cache:
        return _cache["db"]
    inst = None
    try:
        from ...utils import items_db as mod
        for name in ("items_db", "ITEMS_DB", "db", "items"):
            candidate = getattr(mod, name, None)
            if candidate is not None and hasattr(candidate, "get_by_name"):
                inst = candidate
                break
        if inst is None:
            cls = getattr(mod, "ItemsDB", None)
            if cls is not None:
                inst = cls()
    except Exception:
        inst = None
    _cache["db"] = inst
    return inst


def db_item(name: str) -> Optional[Dict[str, Any]]:
    if not name:
        return None
    db = _db()
    if db is None:
        return None
    try:
        found = db.get_by_name(name)
        return found if isinstance(found, dict) else None
    except Exception:
        return None
