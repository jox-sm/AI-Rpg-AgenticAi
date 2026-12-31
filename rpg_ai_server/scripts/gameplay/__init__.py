"""Gameplay scripts facade: inventory, environment, perception."""
from .common import (game_seed, grid_cells, hash01, item_field, observer_int,
                     player_position, text_of, unknown)
from .effects import apply_burn, tick_effects
from .environment_actions import dig_in, dig_up
from .environment_read import dangers_around, mates_and_mobs, resources_around
from .inventory_actions import drop_from_inventory, pick_up_items, use_from_inventory
from .inventory_read import read_inventory, resolve_items, search_inventory
from .inventory_trade import trade_value
from .matrix import build_matrix, inventory_matrix, matrix_block, text_matrix
from .pathing import cells_to_meters, dijkstra_distance, hops_between
from .stats_perception import perceive_entity, reading_accuracy, show_stats

QUERY_TARGET_TOOL = {
    "inventory": "read_inventory",
    "search_inventory": "search_inventory",
    "trade_value": "trade_value",
    "resources": "resources_around",
    "dangers": "dangers_around",
    "mates_mobs": "mates_and_mobs",
    "stats": "show_stats",
}

__all__ = [
    "read_inventory", "search_inventory", "resolve_items", "trade_value",
    "drop_from_inventory", "use_from_inventory", "pick_up_items",
    "resources_around", "dangers_around", "mates_and_mobs", "dig_in", "dig_up",
    "show_stats", "perceive_entity", "reading_accuracy",
    "dijkstra_distance", "hops_between", "cells_to_meters",
    "build_matrix", "inventory_matrix", "matrix_block", "text_matrix",
    "apply_burn", "tick_effects",
    "grid_cells", "player_position", "text_of", "unknown", "hash01",
    "game_seed", "item_field", "observer_int", "QUERY_TARGET_TOOL",
]
