# The last tool plans & edits

Working notes for the changes made on **2026-12-08** to `rpg_ai_server` and the Docker setup.
These are live edits: the source is bind-mounted into the running container, so no image rebuild was needed.

## 1. Two-provider LLM setup (primary + automatic fallback)

**Goal:** main gateway is TokenRouter/"opentoken"; NVIDIA NIM takes over when the primary fails (429, 5xx, timeout, empty envelope).

| File | Change |
|---|---|
| `rpg_ai_server/config/settings.py` | Added `FallbackConfig` (`FALLBACK_*` env vars) exposed as `settings.fallback`. `enabled` is true when both key and base URL are set. |
| `rpg_ai_server/utils/llm_provider.py` | New `ChatProvider` adapter: one endpoint's HTTP client, auth headers, envelope check, lifecycle. |
| `rpg_ai_server/utils/openrouter_client.py` | Composes `primary` + optional `fallback`. On any primary exception, logs a warning and retries with the slot's provider-specific fallback model. Added `slot` arg to `chat_completion` / `chat_json`. |
| `rpg_ai_server/agents/{classifier,flee/tricks,node2,node3,node5,node6}*.py` | Pass `slot=` so fallback maps to the right NIM model. |
| `rpg_ai_server/.env` | Primary `OPENROUTER_*` = TokenRouter + deepseek slug; `FALLBACK_*` = NVIDIA NIM + NIM slugs. |
| `rpg_ai_server/.env.example` | Documented the `FALLBACK_*` variables. |

**Behavior:** primary is always tried first. A single logged switch looks like:
```
[LLM] primary failed (Client error '429 Too Many Requests' ...); switching to fallback provider
```
Successful calls are not logged, so the switch warning is the only per-call provider signal in the logs.

**Note:** NIM's `nemotron-3.5-lightning` model can consume a small `max_tokens` budget entirely on reasoning (a 64-token probe returned empty content). Production budgets are 512–8192.

## 2. Direct answers for inventory queries

**Problem:** "show inventory" was classified as `explore` and passed through the storyteller, producing a long narrative instead of an item dump.

| File | Change |
|---|---|
| `rpg_ai_server/agents/classifier.py` | Deterministic `query` intent for inventory-family requests (`show/list/check/open/view inventory|items|bag|…`); no LLM cost. Classifier prompt now allows `query` too. |
| `rpg_ai_server/agents/query_answer.py` | New pure `format_inventory()` — plain numbered list with quantity, equipped flag, damage, durability, description. |
| `rpg_ai_server/agents/node6_story_generator.py` | Early return on `query`: writes the formatted inventory to `story_output` and skips the story LLM entirely. |

Verified output shape:
```
Inventory (2 items):
1. Iron Sword — equipped, 5 dmg, 80/100 dur
2. Healing Potion — x2 — Restores 1d4+4 HP
```

Scope: inventory-family queries only. "show stats" / "show quests" still narrate (but see Node 4 tools below).

## 3. Node 4 is now a small bounded agent

**Problem:** mechanics ran all six sub-nodes every turn regardless of what the player asked — a fixed workflow, not an agent.

| File | Change |
|---|---|
| `rpg_ai_server/agents/node4_agent/agent.py` | New `node4_agent`: bounded ReAct-style tool chooser. Model returns `{"tool": ..., "reason": ...}`; loop capped at 3 calls (`min(3, MAX_TOOL_CALLS)`). |
| `rpg_ai_server/agents/node4_agent/tools.py` | Tools: `discover` (terrain, nearby entities, quests, resources), `inspect_inventory`, `inspect_stats`, `mechanics` (existing `node4_parallel` fan-out), `none`. |
| `rpg_ai_server/engine/graph_v2.py` | `mechanics` node now runs `node4_agent` instead of `node4_parallel`. |

**Guardrails:**
- `attack` / `flee` always force deterministic mechanics — combat must never depend on a model's tool choice.
- `query` takes the direct-answer path from section 2.
- If the agent chooses no tool, it falls back to mechanics, so every non-query turn still rolls dice (preserves `test_dice_rolls_every_turn`).

**Why a custom loop instead of LangChain `create_agent`:** `langchain-openai` is not installed, and `ChatOpenAI` is deliberately avoided because of the Upstash legacy-TLS monkeypatch. The dispatcher uses the existing direct LLM client, so it inherits the primary/fallback setup from section 1.

## 4. Docker deployment (no rebuild)

`docker-compose.yml` now bind-mounts `./rpg_ai_server` over `/app/rpg_ai_server`, so local source edits run after a restart:

```powershell
# Recreate containers (picks up new .env + compose changes)
docker compose up -d --force-recreate

# Reload Python code after source edits (mounted, no build)
docker compose restart ai-server

# Check status
docker compose ps
Invoke-RestMethod http://localhost:8000/health
```

Existing images: `aiagent-ai-server`, `aiagent-web`. Do **not** use `--build` unless dependencies in `requirements.txt` change.

## 5. Verification

- `python -m pytest -q tests` → **227 passed / 5 failed** (the 5 known `UPSTASH_SEARCH_*`-unset memory tests) before the Node 4 agent was added.
- After adding the agent: `tests/test_new_player_scenarios.py` → **27 passed** (~7.6 min; agent adds LLM calls per turn). The one new failure (`test_dice_rolls_every_turn`) was fixed by the no-tool fallback.
- The full suite was not re-run after that final three-line tweak; expected result is back to 227/5.
- Live logs showed one real 429 → fallback switch during a "show inventory" turn; the turn still completed and pushed output.

## 6. Rollback

```powershell
# Restore the original single-provider NVIDIA config
Copy-Item "D:\AI agent\rpg_ai_server\.env.nvidia-backup" "D:\AI agent\rpg_ai_server\.env" -Force
docker compose restart ai-server
```

Code changes are in the bullets above; none of them are committed. To drop the reasoning-related work entirely: it was already reverted — no `thinking` flags remain in `openrouter_client.py`.

## 7. Open items

- Query turns still pass through the summarizer node (one wasted LLM call) before reaching the direct answer. Shortcut in `graph_v2.py` if leaner turns are wanted.
- "show stats" / "show quests" are not classified as `query`; Node 4 has `inspect_stats` and `discover` tools, but the storyteller may still narrate them.
- TokenRouter's free tier rate-limits under burst load. Client-side throttling / lower `MAX_CONCURRENT_REQUESTS` (currently 16) is not applied yet.
- Context injection can fail on `time_of_day: "unknown"` (not in the `ContextSummary` enum). Normalization fallback not implemented.

---

# 8. Next build — the script system (DESIGN ONLY, nothing implemented yet)

This section is the plan for the next work session. **No code from this section has been written.** It is written so it can be implemented straight through without further decisions.

## 8.0 Ground rules

1. **Never write mechanics from scratch.** Every new script composes existing modules:
   - dice / RNG → `scripts/dice_engine.py`, `agents/mechanics/dice.py`
   - damage / status → `scripts/combat/damage.py`, `scripts/combat/status.py`, `agents/mechanics/damage.py`
   - item data → `utils/items_db.py`, `schemas/types.py::InventoryItem`
   - grid / terrain / movement → `scripts/worldgen/*`, `agents/node2_image_processor.py` grid shape
   - XP / loot / prices → `scripts/economy/*`
   - LLM call → only `utils/openrouter_client.py::chat_json` / `chat_completion`
   - JSON tolerance → `utils/openrouter_client.py::_parse_json_content`
   - coercion → `utils/coerce.py` (`as_dict`, `stat_of`, `to_int`)
   - logging → `utils/logger.py`
   - config → `config/settings.py` (no `os.getenv` in scripts)
2. **Scripts are pure where possible.** A script either returns text (read scripts) or a state patch dict (mutation scripts). No direct Redis writes, no FastAPI imports, no raw `httpx` in scripts.
3. **One script = one job.** Each lives in its own small module under `rpg_ai_server/scripts/gameplay/`, with a facade `scripts/gameplay/__init__.py` re-exporting the public names.
4. **Agent-driven, not workflow-driven.** Node 4's small agent picks which scripts run. Read scripts get shown directly; action scripts produce state patches. Tool calls stay capped (currently 3).
5. **Composability:** `use from inventory` is explicitly "search inventory + other scripts". It must call `search_inventory` and then reuse dice/status/damage scripts. No bespoke combat math.

## 8.1 Proposed file layout

```
rpg_ai_server/scripts/gameplay/
    __init__.py            # facade: re-export public script functions
    common.py              # shared helpers: item lookup, text formatting, RNG seed
    inventory_read.py      # read_inventory, search_inventory
    inventory_trade.py     # trade_value
    inventory_actions.py   # drop_from_inventory, use_from_inventory
    environment_read.py    # resources_around, dangers_around, mates_and_mobs
    environment_actions.py # dig_in, dig_up
    stats_perception.py    # show_stats, perceive_entity
    pathing.py             # dijkstra_distance + cell->meters factor
    effects.py             # burn_on_target, effect tick (reuses combat/status.py)
```
Additional tools are allowed; suggested extras are listed in §8.8.

## 8.2 Inventory scripts

### 8.2.1 `read_inventory`
- **Triggers:** "show inventory", "read inventory", "list items", "my inventory", "what do i have".
- **Input:** `state["inventory"]` (list of `InventoryItem` models or dicts after Redis round-trip — always normalize with `as_dict`).
- **Output (text):** numbered list: name, quantity, equipped flag, damage, durability, description, category.
- **Empty case:** `Inventory is empty.`
- **Implementation note:** supersedes `agents/query_answer.py::format_inventory`; keep that function as a facade that re-exports `read_inventory` so existing imports and tests don't break.
- **State change:** none.

### 8.2.2 `search_inventory`
- **Triggers:** "search inventory for gasoline", "find the sword in my bag", "do i have a potion", "check inventory for rope".
- **Input:** `state["inventory"]`, item name/token from the player's prompt.
- **Matching:** case-insensitive substring on `name` and `item_id`; exact match first, then partial; if several match, list all with a short discriminator.
- **Output (text), detailed status per item:**
  `name, category, quantity, weight, level, power, energy, rarity, damage, durability/max, description, properties (equipped/weapon_type/element), stored_in`.
  - `level` / `power` / `energy` / `rarity`: read from `properties` first; fall back to `utils/items_db.py` lookup by `item_id`/name; default `level=1, power=0, energy=0, rarity=common`.
  - Missing fields are shown as `unknown`, never invented numbers.
- **No match:** `No item matching "<query>" in inventory.`
- **State change:** none.
- **Reuse:** `read_inventory` for the fallback list; `utils/items_db.py` for static stats.

### 8.2.3 `trade_value` (`trade from inventory`)
- **Triggers:** "trade this sword", "how much is my gasoline bottle worth", "sell <item>", "price <item>".
- **Purpose:** value an item for a future trading system; deliberately unstable for unknown/high-rarity items.
- **Base value:** from level, power, energy, damage, rarity weight:
  ```
  base = 10 + 4*level + 3*power + 1*energy + 2*damage
  rarity_multiplier = {common:1, uncommon:1.3, rare:1.8, epic:2.6, legendary:4, S:6}
  ```
  A normal sword (level 1, power 5, common) ≈ `10+4+15 = 29` → round to a display floor of ~100 coins via the existing economy scale; calibrate against the example "normal sword costs 100 coins".
- **Instability:** grows with rarity — this is the defining rule:
  ```
  instability(rarity) = {common:0.05, uncommon:0.12, rare:0.25, epic:0.45, legendary:0.70, S:0.90}
  multiplier = 1 + instability * (2*hash01(item_id + rarity + game_seed) - 1)
  price = max(1, round(base * rarity_multiplier * multiplier))
  ```
  `hash01` must be **deterministic** (stable hash → `[0,1)`), so the same item has the same price within a run. Rare/S items can land far below a common sword: an S-rank mysterious item may price at ~10 coins precisely because nobody recognizes it.
- **Output (text):** item name, rarity, estimated price, and a flavour line about confidence ("nobody here knows what this is" for high instability).
- **State change:** none (valuation only). A later `trade` action can consume this function.
- **Config:** seed source from state (`turn_id` / game seed) so prices are reproducible; no `random` global state.

### 8.2.4 `drop_from_inventory`
- **Triggers:** "drop <item>", "throw away <item>", "remove <item> from bag".
- **Flow:** `search_inventory` to resolve the item → if not found, return a text error; if found, remove **one** stack/unit by `item_id` (exact match beats partial; ambiguous → refuse and ask).
- **Output:** state patch `{"inventory": [...], "tool_results": ["Dropped <name>."]}` plus a note about freed weight/capacity.
- **Guard:** never drop the last equipped weapon silently — report it; still allow if explicitly named.
- **Reuse:** `scripts/economy/*` for weight/capacity math (`CharacterStats.carry_capacity/current_load`).

### 8.2.5 `use_from_inventory`
- **Triggers:** "use <item>", "throw <item> at <target>", "drink <potion>", "break <item>".
- **Definition:** `search_inventory` + existing scripts. No bespoke mechanics.
- **Flow:**
  1. Resolve item via `search_inventory`. If missing → text error, no state change.
  2. Read `properties` tags (`element: fire`, `consumable`, `weapon_type`, `explosive`, `liquid`, `throwable`) from item or `items_db`.
  3. Choose the composable script:
     - healing/consumable → existing healing/status script
     - weapon/thrown → existing `scripts/combat/damage.py` path
     - environment effect (gasoline + flaming bottle on a goblin) → `effects.py::apply_burn` (below)
     - unknown → "You cannot figure out how to use <item>." (no made-up effect)
  4. Roll via `dice_engine` / `agents/mechanics/dice.py`; apply damage/status via combat scripts.
- **Example (explicit requirement):** player has gasoline + flaming bottle, throws it at a goblin:
  - resolve both items, consume charges/quantities,
  - attack roll via dice script,
  - on hit → `effects.apply_burn(target, intensity, duration)` which registers a burning status in the existing status-effect system,
  - subsequent turns tick burn damage through the same damage script,
  - tool result text: "The bottle shatters — <goblin> is burning (3 turns)."
- **Micro-skill rule:** implemented as a composition of existing skills/tools; `use_from_inventory` owns only orchestration and item resolution.
- **State change:** patch with updated `inventory`, `game_data`/`combat` status, `tool_results`.

## 8.3 Environment scripts

All environment reads derive from `state["grid_data"]`: `Dict[image_uuid, List[GridCell]]`, where each cell has `x`, `y`, `terrain` (`Terrain` enum), `entities` (list of `{name, ...}`), and possible elevation/depth metadata. Normalize models with `as_dict`; use `getattr(v, "value", v)` for enums.

### 8.3.1 `resources_around`
- **Triggers:** "what resources are around", "resources here", "what's around me", "trees/rocks/minerals nearby", "any builds here".
- **Logic:** collect cells within view radius of the player's current cell (or whole grid if no position is known), classify terrain/entities into resource buckets: `trees / rocks / minerals / water / plants / builds / loot containers`, count each.
- **Output:** "Within view: 4 trees, 2 rocks, 1 mineral vein, 1 abandoned build." Include absolute cell counts, not invented quantities.
- **State change:** none.

### 8.3.2 `dangers_around` (Dijkstra × distance factor)
- **Triggers:** "what are the dangers", "dangers around", "any monsters nearby", "how far is the goblin".
- **Pathing (`scripts/gameplay/pathing.py`):**
  - Build a weighted 15×15 graph from `grid_data` (4-neighbour; impassable terrain skipped or given high cost).
  - `dijkstra_distance(grid, start, goal)` → cost in **cells**.
  - Conversion: **1 cell = 200 m**. `meters = cells * 200 * terrain_factor` (default factor 1.0; rough terrain raises it).
  - Example: 2 cells away → 400 m. Show both cells and meters for clarity.
- **Output:** hostile entities sorted by distance: `<name> — 2 cells (400 m) away`, plus a short danger note. If no hostiles: "No immediate dangers detected."
- **State change:** none.
- **Reuse:** `scripts/worldgen/movement.py` for passability/world rules; don't duplicate terrain tables.

### 8.3.3 `mates_and_mobs`
- **Triggers:** "show mates and mobs", "who is around", "show friends/teammates/people", "any allies here".
- **Logic:** same Dijkstra distance as §8.3.2, but filter `EntityType` / entity tags for `friendly`, `teammate`, `npc`, `people`, `pet`; hostiles excluded.
- **Output:** `<name> (<kind>) — N cells (M m) away`, sorted nearest first.
- **State change:** none.

### 8.3.4 `dig_in` / `dig_up`
- **Triggers:** "dig in", "dig down", "dig up", "dig into the ground", "climb up".
- **Rules (explicit):**
  - Player can see at most **1 block down** and **1 block up** from their current cell.
  - If on the **surface**: up is the sky (and possibly mobs in the air); down is ground.
  - Digging changes only the current cell / adjacent vertical cell; visibility stays 1 block unless a later tool extends it.
- **State patch:** update `game_data.depth` / `grid_data` cell terrain (e.g. `ground` ↔ `tunnel`), add `tool_results` describing what was found (soil, stone, mineral, hidden entity).
- **Reuse:** `scripts/worldgen/cells.py` / `patches.py` for cell creation and terrain transitions; no new terrain enum.
- **Guard:** refuse to dig through impassable/bedrock cells; report instead of crashing.

## 8.4 Stats perception script

### 8.4.1 `show_stats`
- **Triggers:** "show stats", "my stats", "check stats", "what are my stats", "monster stats", "inspect <target>".
- **Rule:** the result quality has a **positive correlation with the observer's INT and level**:
  - High INT + high level → true numbers.
  - Low INT / low level vs a much stronger target → noise, eventually random letters instead of numbers.
  - Applies to **every** displayed stat (HP, energy/mana, attack, defence, speed, etc.), not just HP.
- **Model:**
  ```
  observer_power = 0.6*int + 0.4*level
  gap = max(0, target_level - observer_level)
  accuracy = clamp( 0.5 + 0.05*observer_power - 0.02*gap , 0.0, 1.0 )
  ```
  - With accuracy ≥ 0.9 → show the true value.
  - Otherwise perturb each numeric value: `shown = round(true * (1 + (1-accuracy)*gauss_like_noise()))`.
  - When accuracy < 0.25 → replace digits with scrambled characters / `?` (the "random letters" case).
- **Examples that must hold:**
  - INT 5 vs goblin (similar level) → readable, near-true stats.
  - INT 5 vs dragon (much higher level) → noise / random letters.
  - INT 50 vs dragon → low noise, may reveal the true number like `3000`.
- **Determinism:** noise seeded by `observer_id + target_id + turn_id`, so a repeated inspection in the same turn is stable; different turns may vary.
- **Output:** labelled table of stats with a confidence line: "Reading is clear." / "Reading is fuzzy." / "The numbers make no sense to you."
- **Reuse:** `stat_of` / `stat_int` from `utils/coerce.py`; `CharacterStats` from `schemas/types.py`; `dice_engine.py` for the noise roll (no new RNG implementation).

## 8.5 Integration into the system

### 8.5.1 Tool registry (`agents/node4_agent/tools.py`)
Add to `TOOL_SPECS`:
```
read_inventory, search_inventory, trade_value, drop_from_inventory, use_from_inventory,
resources_around, dangers_around, mates_and_mobs, dig_in, dig_up, show_stats
```
`run_tool(tool, state, args)` dispatches to `scripts/gameplay/*`; every branch returns either text or a state patch, never raw exceptions.

### 8.5.2 Classifier (`agents/classifier.py`, `schemas/types.py`)
- Add `query_target: str` to `DecisionReport` (default `""`).
- Extend deterministic_pass to set `intent="query"` and `query_target` for read-only requests:
  `inventory`, `search_inventory`, `resources`, `dangers`, `mates_mobs`, `stats`.
- Add a `dig` intent for `dig in/up` (action, not query) so it can be forced to the right tool.
- Keep `attack`/`flee` forcing deterministic mechanics.
- Update `CLASSIFIER_SYSTEM` enum with `query|dig` and the new rule; LLM path can fill `query_target` too.

### 8.5.3 Node 4 agent (`agents/node4_agent/agent.py`)
- `query` → execute the single read script named by `query_target`, no LLM tool choice needed, and place its text in `tool_results` marked as a direct answer.
- `dig` → force `dig_in`/`dig_up` by keyword.
- `attack`/`flee` → unchanged deterministic `node4_parallel`.
- Other intents → bounded model choice over the full tool list; keep max 3 calls.
- Mutations (`drop`, `use`, `trade` if later made actionable) return their state patches merged with `tool_results`.

### 8.5.4 Direct answers to the player (`agents/node6_story_generator.py`)
- On `query` intent, use the direct-answer text from `tool_results` instead of formatting inventory from state again.
- Fallback: if no direct-answer text is present, keep today's `format_inventory(state["inventory"])` behaviour.
- Story LLM is skipped for all query turns, not just inventory.
- Optional later optimization (not in this build): route query turns straight from mechanics to the pusher, skipping the summarizer's LLM call.

### 8.5.5 State contract
Existing keys reused: `inventory`, `grid_data`, `game_data`, `character_stats`, `skills`, `tool_results`, `decision_report`, `turn_id`.
New optional key if needed: `direct_answer_text: str` (must be added to the allowlist in `redis/state_manager.py` before use — do not rely on it being persisted otherwise).
New `game_data` subfields: `depth`, `position`, `cell_visibility` (default 1).

## 8.6 Test plan (write alongside implementation)

- `tests/gameplay/test_inventory_scripts.py` — read/search/no-match, resolve by partial name, trade determinism + rarity instability (S item can price below common sword), drop updates inventory and weight, use composes dice/status (mock the dice/status calls to assert reuse).
- `tests/gameplay/test_environment_scripts.py` — resource counting from a synthetic 15×15 grid; Dijkstra 2 cells → 400 m; friendly vs hostile filtering; dig respects 1-block limit and surface rule.
- `tests/gameplay/test_stats_perception.py` — INT 5 vs goblin readable; INT 5 vs dragon noisy; INT 50 vs dragon near-true 3000; all stats perturbed, not only HP.
- `tests/gameplay/test_agent_integration.py` — query_target routes to the right script without an LLM call; dig forced; attack/flee still deterministic; tool-call cap = 3.
- Run the full suite and compare to the documented baseline (227 passed / 5 known memory failures). New tests must pass; no existing test may regress.

## 8.7 Build order (one step at a time, run tests after each)

1. `scripts/gameplay/common.py` + `__init__.py` facade (pure helpers only).
2. `inventory_read.py` (read + search), switch `query_answer.py` to a facade.
3. `inventory_trade.py` + `inventory_actions.py` (drop, use with effects).
4. `pathing.py` + `environment_read.py` (resources, dangers, mates/mobs).
5. `environment_actions.py` (dig in/up) + `effects.py` (burn/status tick).
6. `stats_perception.py`.
7. Classifier `query_target`/`dig` + `DecisionReport` field.
8. Node 4 tool registry and dispatch + node6 direct-answer change.
9. Full suite, container restart, live smoke test of each trigger phrase.

## 8.8 Optional extra tools (add if cheap, not required)

- `inspect_quests` — active quests from `context_summary`.
- `check_coins` — currency from `game_data` (pairs with `trade_value`).
- `equip_from_inventory` — reuse `agents/mechanics/inventory.py::EQUIP_RE` logic.
- `list_skills` — current skills from state, reusing `utils/coerce.py::model_list`.
- `where_am_i` — current biome/coords via `scripts/worldgen/movement.py`.

## 8.9 Explicit non-goals for this build

- No actual trading transaction (only valuation).
- No new terrain types or new item schema fields (use `properties` + `items_db`).
- No new LLM provider or model slot; all model calls still go through the existing primary/fallback client.
- No reasoning/thinking flags (that work was cancelled earlier).
- No image rebuild — source is bind-mounted into the container.

---

# 9. Section 8 build result (implemented 2026-12-08)

Section 8 was reviewed by a planner, a critic and an inline validator (the validator subagent hit a free-usage limit and was replaced by direct repo checks). The critic's findings were folded in, then the plan was implemented.

## What was built

| Area | Files |
|---|---|
| Gameplay scripts | `rpg_ai_server/scripts/gameplay/` — `common.py`, `item_lookup.py`, `inventory_read.py`, `inventory_trade.py`, `inventory_actions.py`, `effects.py`, `pathing.py`, `environment_read.py`, `environment_actions.py`, `stats_perception.py`, facade `__init__.py` |
| Agent layer | `agents/node4_agent/tools.py` (16-tool registry, `run_tool → {text, patch}`), `agents/node4_agent/agent.py` (query/dig/use routing, patch merge, additive mechanics) |
| Classifier | `query_target` + `dig`/`use` intents, keyword tables, priority before attack/flee |
| Schemas | `DecisionReport.query_target`, `GameState.direct_answer_text` |
| Persistence | `engine/orchestrator.py` allowlist + save fields for `direct_answer_text` |
| Direct answers | `agents/node6_story_generator.py` uses `direct_answer_text` → last tool result → inventory fallback |
| Facade | `agents/query_answer.py` delegates to `read_inventory(include_category=False)` |
| Tests | `tests/gameplay/test_gameplay_scripts.py` (14 tests) |

## Critic findings that changed the implementation

- INT is read from `CharacterStats.skills` (SkillType key), then top-level skills, then 10 — `CharacterStats` has no `intelligence` field.
- Grid cells are normalized from `GridCell.cell` (tuple), not `x`/`y`; `grid_data` may be keyed `"all"` or by image UUID.
- `player_pos {x,y,depth}` is the single source of truth; no duplicate `position`/`depth` keys.
- Dig writes through `patch_cell` on a deep-copied `game_data` and uses `player_pos.depth`.
- Trade seeds from `world_seed`/`uuid` (never `turn_id` first), uses `round_half_up`, maps `mythic` → mystery pricing alongside `S`.
- Stats noise is seeded (`_seeded_rng`), clamped at 0, and scrambles digits to letters below 0.30 accuracy.
- Read tools are **additive**: mechanics always runs for non-query turns, so dice, movement and world expansion can never be suppressed by a tool choice.
- `run_tool` returns `{"text", "patch"}` so mutation patches are merged instead of stringified.

## Verification

- `tests/gameplay` → **14 passed**.
- `test_border_expansion_grows_window`, `test_dice_rolls_every_turn` → pass after the additive-mechanics fix.
- Full suite → **240 passed / 6 failed**, where 5 are the known `UPSTASH_SEARCH_*` memory tests and the 6th was the border-expansion regression, now fixed and re-verified.

## Remaining open items

- Query turns still pass through the summarizer LLM call before the direct answer.
- 429 throttling on TokenRouter under burst load is still unhandled (no retry/backoff in the client).
- Context injection can still fail on `time_of_day: "unknown"` (enum mismatch).
- `use_from_inventory` currently resolves fire/heal effects; non-fire item effects fall back to "cannot use".
