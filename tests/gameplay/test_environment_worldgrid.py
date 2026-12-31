"""Environment reads from the world grid (the source that actually has data)."""
from rpg_ai_server.agents.classifier import deterministic_pass
from rpg_ai_server.scripts.gameplay import dangers_around, mates_and_mobs, resources_around

_BIOME = "Flooded Ruins"
_RESOURCES = "Ancient artifacts sunken gold magical relics coral growth"


def _world(overrides=None):
    overrides = overrides or {}
    grid = []
    for x in range(6):
        column = []
        for y in range(6):
            column.append({
                "x": x, "y": y, "biome": _BIOME, "resources": _RESOURCES,
                "buildings": "", "npcs": "", "enemies": "", "features": "",
                **overrides.get((x, y), {}),
            })
        grid.append(column)
    return grid


def _state(grid, x=3, y=3):
    return {"uuid": "world-test", "game_data": {"grid": grid,
                                               "player_pos": {"x": x, "y": y, "depth": 0}}}


def test_resources_use_world_grid_not_grid_data():
    grid = _world({(3, 3): {"buildings": "Quarry, Mine"}})
    text = resources_around(_state(grid))
    assert "Standing at (3,3): Flooded Ruins." in text
    assert "Under your feet: " + _RESOURCES + "." in text
    assert "Resources around: " + _RESOURCES + "." in text
    assert "Quarry" in text and "Mine" in text


def test_resources_empty_world_says_nothing_listed():
    grid = _world({(x, y): {"resources": ""} for x in range(6) for y in range(6)})
    text = resources_around(_state(grid))
    assert "no listed resources" in text


def test_dangers_from_enemies_field_nearest_wins():
    grid = _world({
        (4, 3): {"enemies": "Giant Rat"},     # 1 cell away
        (1, 0): {"enemies": "Giant Rat"},     # far duplicate
        (3, 2): {"enemies": "Water Elemental"},
    })
    text = dangers_around(_state(grid))
    assert "- Giant Rat — 1 cells (200 m) away" in text
    assert text.count("Giant Rat") == 1
    assert "Water Elemental" in text


def test_allies_from_npcs_field():
    grid = _world({(2, 3): {"npcs": "Simon the Smith, Rosa the Rug Seller"}})
    text = mates_and_mobs(_state(grid))
    assert "Simon the Smith" in text
    assert "Rosa the Rug Seller" in text
    assert "200 m" in text


def test_no_enemies_and_no_npcs():
    grid = _world()
    assert dangers_around(_state(grid)) == "No immediate dangers detected."
    assert mates_and_mobs(_state(grid)) == "No allies detected."


def test_buildings_are_single_cell_with_realistic_sizes():
    grid = _world({(3, 3): {"buildings": "Quarry"},
                   (4, 3): {"buildings": "Quarry"},
                   (2, 3): {"buildings": "Tavern"}})
    text = resources_around(_state(grid))
    assert text.count("Quarry") == 1          # anchored once, never spanning cells
    assert "Quarry ≈90 m" in text
    assert "Tavern ≈40 m" in text
    assert "one per cell" in text


def test_non_combat_requests_go_to_semantic_routing():
    # No keyword tables: these leave the deterministic fast-path and are
    # routed semantically by the classifier LLM / node-4 tool chooser.
    for prompt in ("pick all nearby items up", "what are nearby entities?",
                   "who is around", "what are nearby resources?", "show inventory"):
        assert deterministic_pass(prompt, False) is None


def test_combat_verbs_stay_deterministic():
    assert deterministic_pass("attack the goblin", False)["intent"] == "attack"
    assert deterministic_pass("run away from the troll", False)["intent"] == "flee"
