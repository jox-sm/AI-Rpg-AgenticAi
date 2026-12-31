"""Gameplay script tests: inventory, environment, perception, agent routing."""
import asyncio

from rpg_ai_server.agents import node4_agent as agent_pkg
from rpg_ai_server.agents.node4_agent import agent as agent_mod
from rpg_ai_server.agents.query_answer import format_inventory
from rpg_ai_server.scripts.gameplay import (
    cells_to_meters,
    dangers_around,
    dig_in,
    dig_up,
    hops_between,
    mates_and_mobs,
    perceive_entity,
    read_inventory,
    reading_accuracy,
    resources_around,
    search_inventory,
    trade_value,
)

_ITEMS = [
    {"item_id": "sword", "name": "Iron Sword", "quantity": 1, "weight": 2.5,
     "properties": {"equipped": True, "rarity": "common", "level": 1, "power": 5}},
    {"item_id": "orb", "name": "Mysterious Orb", "quantity": 1,
     "properties": {"rarity": "S"}},
    {"item_id": "potion", "name": "Healing Potion", "quantity": 2,
     "description": "Restores HP"},
]

_STATE = {"uuid": "t-game", "turn_id": "t1", "inventory": _ITEMS,
          "game_data": {"world_seed": "seed-42", "player_pos": {"x": 0, "y": 0, "depth": 0}},
          "character_stats": {"level": 5, "health": 40, "max_health": 50,
                              "skills": {"intelligence": 5}}}


def _grid():
    return {"all": [
        {"cell": (0, 0), "terrain": "plains", "entities": []},
        {"cell": (1, 0), "terrain": "plains",
         "entities": [{"name": "Rook", "type": "npc"}]},
        {"cell": (2, 0), "terrain": "plains",
         "entities": [{"name": "Goblin", "type": "monster"}]},
        {"cell": (3, 0), "terrain": "forest", "entities": []},
        {"cell": (4, 0), "terrain": "forest", "entities": []},
        {"cell": (5, 0), "terrain": "mountains", "entities": []},
    ]}


# ── inventory ──

def test_inventory_legacy_shape():
    out = format_inventory(_ITEMS)
    assert out.startswith("Inventory (3 items):\n1. Iron Sword — equipped")
    assert format_inventory([]) == "Inventory is empty."


def test_inventory_category_toggle():
    assert ", weapon" not in read_inventory([{"name": "X", "category": "weapon"}], include_category=False)
    assert "weapon" in read_inventory([{"name": "X", "category": "weapon"}])


def test_search_exact_then_partial_and_no_match():
    state = {"inventory": _ITEMS}
    assert "(id: potion)" in search_inventory(state, "potion")
    assert search_inventory(state, "gasoline") == 'No item matching "gasoline" in inventory.'


def test_trade_is_deterministic_and_calibrated():
    first, second = trade_value(_STATE, "sword"), trade_value(_STATE, "sword")
    assert first == second
    assert "estimated 100 coins." in first


def test_trade_s_rank_can_be_cheap():
    # Sweep the seed space: an S-rank item must be able to price below a common sword.
    prices = {trade_value({**_STATE, "game_data": {"world_seed": f"s{i}"}}, "orb")
              for i in range(40)}
    assert any("estimated 1" in p or "estimated 2" in p or "estimated 3" in p for p in prices)


# ── environment ──

def test_hops_and_meters():
    from rpg_ai_server.scripts.gameplay.common import grid_cells
    cells = grid_cells(_grid())
    assert hops_between(cells, (0, 0), (2, 0)) == 2
    assert cells_to_meters(2) == 400


def test_dangers_and_allies_filter():
    state = {**_STATE, "grid_data": _grid()}
    dangers = dangers_around(state)
    mates = mates_and_mobs(state)
    assert "Goblin" in dangers and "Rook" not in dangers
    assert "Rook (npc) — 1 cells (200 m) away" in mates and "Goblin" not in mates


def test_resources_counted():
    text = resources_around({**_STATE, "grid_data": _grid()})
    assert "2 trees" in text and "1 rocks" in text


def test_dig_down_and_up_roundtrip():
    down = dig_in(_STATE)
    assert down["game_data"]["player_pos"]["depth"] == 1
    assert "dig down into the ground" in down["tool_results"][0]
    up_state = {**_STATE, "game_data": down["game_data"]}
    up = dig_up(up_state)
    assert up["game_data"]["player_pos"]["depth"] == 0


# ── perception ──

def test_accuracy_tiers():
    assert reading_accuracy(5, 5, 5) >= 0.85
    assert 0.30 <= reading_accuracy(5, 1, 10) < 0.85
    assert reading_accuracy(5, 1, 25) < 0.30
    assert reading_accuracy(50, 10, 10) == 1.0


def test_scrambled_and_true_readings():
    dragon = {"name": "Dragon", "level": 25, "health": 3000, "max_health": 3000}
    weak = perceive_entity({"uuid": "a"}, dragon, "t1", observer_int=5, observer_level=1)
    strong_target = {"name": "Dragon", "level": 10, "health": 3000, "max_health": 3000}
    strong = perceive_entity({"uuid": "a"}, strong_target, "t1", observer_int=50, observer_level=10)
    assert weak["scrambled"] and weak["shown"]["HP"].count("/") == 0
    assert strong["shown"]["HP"] == "3000/3000"


def test_perception_is_turn_deterministic():
    target = {"name": "Goblin", "level": 5, "health": 18, "max_health": 18}
    a = perceive_entity({"uuid": "a"}, target, "t1", observer_int=5, observer_level=5)
    b = perceive_entity({"uuid": "a"}, target, "t1", observer_int=5, observer_level=5)
    assert a["shown"] == b["shown"]


# ── agent routing ──

def test_query_routes_without_llm(monkeypatch):
    async def boom(*args, **kwargs):
        raise AssertionError("LLM must not be called for query routing")

    monkeypatch.setattr(agent_mod, "_choose_tool", boom)
    state = {**_STATE, "prompt": "show inventory",
             "decision_report": {"intent": "query", "query_target": "inventory"}}
    out = asyncio.run(agent_mod.node4_agent(state))
    assert out["direct_answer_text"].startswith("Inventory (")
    assert out["tool_results"] == [out["direct_answer_text"]]


def test_attack_stays_deterministic(monkeypatch):
    calls = []

    async def sentinel(state):
        calls.append(True)
        return {"tool_results": ["- dice: roll=1"], "turn_id": state.get("turn_id", "")}

    monkeypatch.setattr(agent_mod, "node4_parallel", sentinel)
    out = asyncio.run(agent_mod.node4_agent({**_STATE, "decision_report": {"intent": "attack"}}))
    assert calls == [True] and out["tool_results"] == ["- dice: roll=1"]
