"""Node 4 agent routing/merging and Node 6 direct answers, without any LLM."""
import asyncio

from rpg_ai_server.agents import node6_story_generator as node6
from rpg_ai_server.agents.classifier import deterministic_pass
from rpg_ai_server.agents.node4_agent import agent as agent_mod
from rpg_ai_server.scripts.gameplay import pick_up_items

_STATE = {
    "uuid": "agent-test", "turn_id": "t1", "prompt": "dig up",
    "inventory": [{"item_id": "rope", "name": "Rope", "quantity": 1, "weight": 1.0},
                  {"item_id": "torch", "name": "Torch", "quantity": 2, "weight": 0.5}],
    "game_data": {"player_pos": {"x": 0, "y": 0, "depth": 0}},
    "character_stats": {"level": 1, "health": 10, "max_health": 10},
}


def _run(coro):
    return asyncio.run(coro)


def test_dig_is_forced_without_llm(monkeypatch):
    async def boom(*args, **kwargs):
        raise AssertionError("LLM must not be called for dig routing")

    monkeypatch.setattr(agent_mod, "_choose_tool", boom)
    state = {**_STATE, "decision_report": {"intent": "dig", "query_target": "dig_up"}}
    out = _run(agent_mod.node4_agent(state))
    assert "dig up toward the sky" in "\n".join(out["tool_results"])


def test_tool_loop_is_capped_at_three(monkeypatch):
    calls = []

    async def always_discover(state, history):
        calls.append(1)
        return "discover"

    async def sentinel(state):
        return {"tool_results": ["- dice: roll=1"], "turn_id": state.get("turn_id", "")}

    monkeypatch.setattr(agent_mod, "_choose_tool", always_discover)
    monkeypatch.setattr(agent_mod, "node4_parallel", sentinel)
    out = _run(agent_mod.node4_agent({**_STATE, "decision_report": {"intent": "explore"}}))
    assert len(calls) == 3
    assert out["tool_results"][-1] == "- dice: roll=1"  # mechanics still ran


def test_no_tool_still_runs_mechanics(monkeypatch):
    ran = []

    async def choose_none(state, history):
        return "none"

    async def sentinel(state):
        ran.append(True)
        return {"tool_results": ["- dice: roll=7"], "turn_id": state.get("turn_id", "")}

    monkeypatch.setattr(agent_mod, "_choose_tool", choose_none)
    monkeypatch.setattr(agent_mod, "node4_parallel", sentinel)
    out = _run(agent_mod.node4_agent({**_STATE, "decision_report": {"intent": "explore"}}))
    assert ran == [True]
    assert out["tool_results"] == ["- dice: roll=7"]


def test_mutation_tool_patch_is_merged(monkeypatch):
    async def choose_drop_once(state, history):
        return "drop_from_inventory" if not history else "none"

    async def sentinel(state):
        return {"tool_results": ["- dice: roll=1"], "turn_id": state.get("turn_id", "")}

    monkeypatch.setattr(agent_mod, "_choose_tool", choose_drop_once)
    monkeypatch.setattr(agent_mod, "node4_parallel", sentinel)
    out = _run(agent_mod.node4_agent({**_STATE, "prompt": "drop rope",
                                     "decision_report": {"intent": "explore"}}))
    assert len(out["inventory"]) == 1
    assert any("Dropped Rope" in line for line in out["tool_results"])


def test_pickup_moves_ground_items_to_inventory():
    state = {**_STATE, "game_data": {
        "player_pos": {"x": 0, "y": 0, "depth": 0},
        "grid": [[{"x": 0, "y": 0, "items": [{"name": "Iron Dagger", "quantity": 1}]},
                  {"x": 1, "y": 0, "items": []}]],
    }}
    patch = pick_up_items(state)
    assert any(i["name"] == "Iron Dagger" for i in patch["inventory"])
    assert patch["game_data"]["grid"][0][0]["items"] == []
    assert patch["tool_results"][0].startswith("Picked up: Iron Dagger")


def test_pickup_empty_ground_is_honest():
    patch = pick_up_items({**_STATE, "game_data": {"player_pos": {"x": 0, "y": 0, "depth": 0}}})
    assert patch["tool_results"] == ["No loose items to pick up nearby."]


def test_pickup_intent_reaches_agent(monkeypatch):
    called = []

    async def fake_run_tool(tool, state, args=None):
        called.append(tool)
        return {"text": "Picked up: Rope.", "patch": {}}

    monkeypatch.setattr(agent_mod, "run_tool", fake_run_tool)
    state = {**_STATE, "decision_report": {"intent": "pickup"}}
    out = _run(agent_mod.node4_agent(state))
    assert called == ["pick_up_items"]
    assert out["tool_results"] == ["Picked up: Rope."]


def test_node6_query_uses_direct_answer_and_skips_llm(monkeypatch):
    def boom():
        raise AssertionError("story LLM must not be called for query turns")

    monkeypatch.setattr(node6, "get_openrouter_direct", boom)
    state = {**_STATE, "decision_report": {"intent": "query"},
             "direct_answer_text": "INV-ANSWER"}
    out = _run(node6.node6_story_generator(state))
    assert out["story_output"] == "INV-ANSWER"
    assert out["direct_answer"] is True


def test_node6_query_falls_back_to_tool_results_then_inventory():
    state = {**_STATE, "decision_report": {"intent": "query"},
             "tool_results": ["FALLBACK-ANSWER"]}
    assert _run(node6.node6_story_generator(state))["story_output"] == "FALLBACK-ANSWER"

    bare = {**_STATE, "decision_report": {"intent": "query"}}
    assert _run(node6.node6_story_generator(bare))["story_output"].startswith("Inventory (")


def test_query_returns_matrix_extra_desc():
    state = {**_STATE, "decision_report": {"intent": "query", "query_target": "inventory"}}
    out = _run(agent_mod.node4_agent(state))
    desc = out["Extra_desc"]
    assert desc["style"] == "matrix"
    assert desc["headers"][1] == "Item"
    assert len(desc["rows"]) == len(state["inventory"])
