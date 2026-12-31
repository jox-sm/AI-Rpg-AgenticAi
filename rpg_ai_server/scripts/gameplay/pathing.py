"""Grid pathing: BFS hops (cells) and weighted Dijkstra cost."""
from __future__ import annotations

from heapq import heappop, heappush
from typing import Any, Dict, List, Optional, Tuple

from .common import METERS_PER_CELL

# Entering a cell costs this much "cell" (terrain slows travel).
TERRAIN_COST = {
    "plains": 1.0, "city": 1.0, "road": 1.0, "unknown": 1.0,
    "forest": 1.25, "savanna": 1.25, "swamp": 1.25, "tundra": 1.25,
    "jungle": 1.5, "cave": 1.5, "dungeon": 1.5, "ruins": 1.5, "mountains": 1.5,
    "volcano": 2.0, "river": 2.0, "ocean": 2.0,
}
# How rough the terrain makes a "cell" in metres.
TERRAIN_FACTOR = dict(TERRAIN_COST)

_IMPASSABLE = {"ocean", "river"}


def _index(cells: List[Dict[str, Any]]) -> Dict[Tuple[int, int], Dict[str, Any]]:
    return {(int(c["x"]), int(c["y"])): c for c in cells}


def _neighbours(node: Tuple[int, int]):
    x, y = node
    return ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))


def _terrain(cell: Dict[str, Any]) -> str:
    return str(cell.get("terrain", "unknown")).lower()


def hops_between(cells: List[Dict[str, Any]], start: Tuple[int, int],
                 goal: Tuple[int, int]) -> Optional[int]:
    """Unweighted BFS distance in grid steps (None if unreachable)."""
    index = _index(cells)
    if start == goal:
        return 0
    if start not in index or goal not in index:
        return None
    seen = {start}
    frontier = [start]
    steps = 0
    while frontier:
        steps += 1
        nxt: List[Tuple[int, int]] = []
        for node in frontier:
            for neighbour in _neighbours(node):
                if neighbour in seen or neighbour not in index:
                    continue
                if _terrain(index[neighbour]) in _IMPASSABLE:
                    continue
                if neighbour == goal:
                    return steps
                seen.add(neighbour)
                nxt.append(neighbour)
        frontier = nxt
    return None


def dijkstra_distance(cells: List[Dict[str, Any]], start: Tuple[int, int],
                      goal: Tuple[int, int]) -> Optional[int]:
    """Weighted shortest-path cost, rounded to whole cells (None if unreachable)."""
    index = _index(cells)
    if start == goal:
        return 0
    if start not in index or goal not in index:
        return None
    dist: Dict[Tuple[int, int], float] = {start: 0.0}
    heap: List[Tuple[float, Tuple[int, int]]] = [(0.0, start)]
    while heap:
        cost, node = heappop(heap)
        if node == goal:
            return int(round(cost))
        if cost > dist.get(node, float("inf")):
            continue
        for neighbour in _neighbours(node):
            if neighbour not in index:
                continue
            terrain = _terrain(index[neighbour])
            if terrain in _IMPASSABLE:
                continue
            new_cost = cost + TERRAIN_COST.get(terrain, 1.0)
            if new_cost < dist.get(neighbour, float("inf")):
                dist[neighbour] = new_cost
                heappush(heap, (new_cost, neighbour))
    return None


def terrain_factor(cells: List[Dict[str, Any]], start: Tuple[int, int],
                   goal: Tuple[int, int]) -> float:
    index = _index(cells)
    worst = 1.0
    for key in (start, goal):
        cell = index.get(key)
        if cell:
            worst = max(worst, TERRAIN_FACTOR.get(_terrain(cell), 1.0))
    return worst


def cells_to_meters(cells: int, factor: float = 1.0) -> int:
    """1 cell = 200 m; terrain factor stretches the real-world distance."""
    return max(0, int(round(cells * METERS_PER_CELL * max(0.1, factor))))
