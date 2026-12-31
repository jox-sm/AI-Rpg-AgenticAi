"""Read-only environment scripts: resources, dangers and allies.

Primary source is the world grid in `game_data["grid"]` (cells carry
resources/buildings/npcs/enemies). `grid_data` is only a fallback: worldgen
collapses unknown biomes to terrain "unknown", which hides everything.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from ...utils.coerce import as_dict
from .common import VIEW_RADIUS, grid_cells, player_position, text_of
from .pathing import cells_to_meters, hops_between, terrain_factor

_HOSTILE = {"monster", "hostile", "boss", "enemy"}
_FRIENDLY = {"npc", "friendly", "neutral", "animal", "pet", "teammate", "ally", "people"}


def _world_cells(state: Dict[str, Any]) -> List[Dict[str, Any]]:
    game_data = as_dict(state.get("game_data")) or {}
    grid = game_data.get("grid") if isinstance(game_data, dict) else None
    out: List[Dict[str, Any]] = []
    if isinstance(grid, list):
        for row in grid:
            for cell in row or []:
                if isinstance(cell, dict) and "x" in cell and "y" in cell:
                    out.append({
                        "x": int(cell["x"]), "y": int(cell["y"]),
                        "terrain": str(cell.get("biome") or "unknown"),
                        "raw": cell,
                    })
    return out


def _in_view(cells: List[Dict[str, Any]], start: Tuple[int, int],
             radius: int = VIEW_RADIUS) -> List[Dict[str, Any]]:
    near = [c for c in cells
            if abs(c["x"] - start[0]) + abs(c["y"] - start[1]) <= radius]
    return near or cells


def _names(raw: Any) -> List[str]:
    text = str(raw or "")
    return [part.strip() for part in text.split(",") if part.strip()]


# A building is a point of interest inside ONE cell (200 m), never a multi-cell
# object. Footprint is estimated from its name; unknown kinds get a modest default.
_BUILDING_SIZE = (
    ("palace", 120), ("arena", 120), ("manor", 100), ("academy", 100),
    ("temple", 90), ("market", 90), ("quarry", 90), ("mine", 80),
    ("library", 60), ("mill", 60), ("tower", 40), ("workshop", 40),
    ("tavern", 40), ("shop", 35), ("apartment", 30), ("house", 25),
    ("cottage", 20), ("smith", 25),
)


def _building_size(name: str) -> int:
    low = name.lower()
    for key, size in _BUILDING_SIZE:
        if key in low:
            return size
    return 30


def _distances(cells: List[Dict[str, Any]], start: Tuple[int, int]) -> Dict[Tuple[int, int], Tuple[int, int]]:
    out: Dict[Tuple[int, int], Tuple[int, int]] = {}
    for cell in cells:
        goal = (cell["x"], cell["y"])
        hops = hops_between(cells, start, goal)
        if hops is None:
            out[goal] = (-1, -1)
        else:
            out[goal] = (hops, cells_to_meters(hops, terrain_factor(cells, start, goal)))
    return out


def resources_around(state: Dict[str, Any]) -> str:
    game_data = as_dict(state.get("game_data")) or {}
    start = player_position(game_data)[:2]
    world = _world_cells(state)
    if not world:
        return _resources_from_grid(state)
    here = next((c for c in world if (c["x"], c["y"]) == start), None)
    structures = _in_view(world, start, radius=4)  # buildings: up to 4 cells
    resources: List[str] = []
    buildings: List[str] = []
    features: List[str] = []
    # Loose resources: the player's own cell only.
    for cell in ([here] if here else []):
        raw = cell["raw"]
        for res in _names(raw.get("resources")):
            if res not in resources:
                resources.append(res)
        for f in _names(raw.get("features")):
            if f not in features:
                features.append(f)
    for cell in structures:
        for b in _names(cell["raw"].get("buildings")):
            if b not in buildings:
                buildings.append(b)
    lines: List[str] = []
    if here:
        lines.append(f"Standing at ({start[0]},{start[1]}): {here['terrain']}.")
        here_res = _names(here["raw"].get("resources"))
        if here_res:
            lines.append("Under your feet: " + ", ".join(here_res) + ".")
    if resources:
        lines.append("Resources around: " + ", ".join(resources) + ".")
    if buildings:
        shown = ", ".join(f"{b} ≈{_building_size(b)} m" for b in buildings[:8])
        if len(buildings) > 8:
            shown += " ..."
        lines.append(
            f"Structures within 4 cells ({len(structures)} cells of 200 m): "
            f"{len(buildings)} total (one per cell — {shown}).")
    if features:
        lines.append("Features: " + ", ".join(features[:10]) + ".")
    if not resources and not buildings and not features:
        lines.append("In this cell: no listed resources or features; no structures within 4 cells.")
    return "\n".join(lines)


def _resources_from_grid(state: Dict[str, Any]) -> str:
    cells = grid_cells(state.get("grid_data"))
    buckets = {"trees": ("forest", "jungle"), "rocks": ("mountains", "volcano"),
               "mineral veins": ("cave", "dungeon", "ruins")}
    counts = {label: sum(1 for c in cells if str(c["terrain"]).lower() in terrains)
              for label, terrains in buckets.items()}
    parts = [f"{n} {label}" for label, n in counts.items() if n]
    if not parts:
        return "Within view: nothing notable."
    return "Within view: " + ", ".join(parts) + "."


def _non_entity_names(world: List[Dict[str, Any]]) -> set:
    """Buildings, events and factions are places/things, not entities."""
    excluded: set = set()
    for cell in world:
        for field in ("buildings", "events", "factions"):
            for name in _names(cell["raw"].get(field)):
                excluded.add(name.lower())
    return excluded


def _entities_from_world(state: Dict[str, Any], key: str) -> List[Tuple[int, int, str]]:
    game_data = as_dict(state.get("game_data")) or {}
    start = player_position(game_data)[:2]
    world = _world_cells(state)
    if not world:
        return []
    near = _in_view(world, start, radius=max(VIEW_RADIUS, 6))
    distances = _distances(near, start)
    excluded = _non_entity_names(world)
    nearest: Dict[str, Tuple[int, int]] = {}
    for cell in near:
        for name in _names(cell["raw"].get(key)):
            if name.lower() in excluded or name.lower().startswith("faction"):
                continue
            hops, meters = distances.get((cell["x"], cell["y"]), (-1, -1))
            if name not in nearest or (hops >= 0 and (nearest[name][0] < 0 or hops < nearest[name][0])):
                nearest[name] = (hops, meters)
    rows = [(h, m, n) for n, (h, m) in nearest.items()]
    return sorted(rows, key=lambda r: (r[0] < 0, r[0], r[2].lower()))


def _format_rows(title: str, rows: List[Tuple[int, int, str]], empty: str) -> str:
    if not rows:
        return empty
    lines = [title]
    for hops, meters, name in rows:
        if hops < 0:
            lines.append(f"- {name} — out of reach")
        else:
            lines.append(f"- {name} — {hops} cells ({meters} m) away")
    return "\n".join(lines)


def dangers_around(state: Dict[str, Any]) -> str:
    rows = _entities_from_world(state, "enemies")
    if rows:
        return _format_rows("Dangers nearby:", rows, "No immediate dangers detected.")
    grid = grid_cells(state.get("grid_data"))
    found = _grid_entities(grid, _HOSTILE, player_position(as_dict(state.get("game_data")) or {})[:2])
    return _format_rows("Dangers nearby:", found, "No immediate dangers detected.")


def mates_and_mobs(state: Dict[str, Any]) -> str:
    rows = _entities_from_world(state, "npcs")
    if rows:
        return _format_rows("Nearby allies:", rows, "No allies detected.")
    grid = grid_cells(state.get("grid_data"))
    found = _grid_entities(grid, _FRIENDLY, player_position(as_dict(state.get("game_data")) or {})[:2])
    return _format_rows("Nearby allies:", found, "No allies detected.")


def _grid_entities(cells: List[Dict[str, Any]], wanted: set,
                   start: Tuple[int, int]) -> List[Tuple[int, int, str]]:
    rows: List[Tuple[int, int, str]] = []
    seen: set = set()
    for cell in cells:
        for entity in cell["entities"]:
            data = as_dict(entity) or {}
            kind = str(data.get("type") or data.get("kind") or "").lower() if isinstance(data, dict) else ""
            name = str(data.get("name") or "unknown") if isinstance(data, dict) else text_of(entity)
            if kind not in wanted or name in seen:
                continue
            seen.add(name)
            label = f"{name} ({kind})"
            goal = (cell["x"], cell["y"])
            hops = hops_between(cells, start, goal)
            if hops is None:
                rows.append((-1, -1, label))
            else:
                rows.append((hops, cells_to_meters(hops, terrain_factor(cells, start, goal)), label))
    return sorted(rows, key=lambda r: (r[0] < 0, r[0], r[2].lower()))
