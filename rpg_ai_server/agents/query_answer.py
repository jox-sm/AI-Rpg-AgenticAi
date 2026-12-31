"""Compatibility facade: inventory formatting now lives in gameplay scripts."""
from __future__ import annotations

from typing import Any, List

from ..scripts.gameplay.inventory_read import read_inventory


def format_inventory(items: List[Any]) -> str:
    """Legacy output shape kept byte-for-byte for existing callers."""
    return read_inventory(items, include_category=False)
