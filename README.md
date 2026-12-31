# RPG AI Quest

An asynchronous, open-world RPG game engine with a FastAPI server and a LangGraph pipeline. The server processes player turns, applies game mechanics, and returns generated story text. This project is a work in progress.

## What it includes

- A FastAPI gameplay API and an asynchronous request engine.
- A LangGraph flow for classifying turns, updating the world, running conditional tools, applying mechanics, refreshing context, and generating a response.
- Redis-backed input queues, output records, game state, counters, and locks. Upstash Redis is supported through one REST instance and the `input:`, `output:`, and `games:` key prefixes.
- Optional game-memory search through Upstash Search.
- Configurable OpenRouter models and an optional fallback model provider.
- Game systems and design notes in `rpg_ai_server/`, `plan/`, and `WORLD_GENERATOR.md`.

## Architecture

```text
Client
  |
  v
FastAPI gameplay API
  |
  +--> input:queue --> MultiTaskEngine --> LangGraph turn pipeline
  |                                        classifier
  |                                          -> world generation
  |                                          -> conditional tools
  |                                          -> mechanics
  |                                          -> context and story
  |                                          -> output
  |
  +<-- output record <-----------------------+

Redis stores queues, game state, locks, and output. Upstash Search can store and retrieve game memories.
```

The graph runs these stages in order: classifier, world generation, conditional search/image/redescription tools when requested, mechanics, context refresh, summarization, story generation, and output. A turn can use several conditional tools, subject to configured loop and request limits.

## Quick start

### Requirements

- Python 3.10 or newer.
- An Upstash Redis REST instance.
- An OpenRouter API key.
- An Upstash Search index only if you want game-memory features.

### Install

From the repository root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item rpg_ai_server/.env.example rpg_ai_server/.env
```

On macOS or Linux, activate the environment with `source .venv/bin/activate` and copy the example with `cp rpg_ai_server/.env.example rpg_ai_server/.env`.

Edit `rpg_ai_server/.env` and set these values:

```dotenv
UPSTASH_REDIS_REST_URL=https://your-instance.upstash.io
UPSTASH_REDIS_REST_TOKEN=your-redis-token
OPENROUTER_API_KEY=your-openrouter-key
```

To enable game memory and save endpoints, also set `UPSTASH_SEARCH_REST_URL` and `UPSTASH_SEARCH_REST_TOKEN`. Without those values, the gameplay pipeline can run, but memory endpoints are unavailable.

### Run the API and engine

```bash
python -m uvicorn rpg_ai_server.api:app --port 8000
```

Check that the API is responding:

```text
http://localhost:8000/health
```

The combined app starts the API and one engine in the same process. For other run modes and Docker instructions, see [the server README](rpg_ai_server/README.md).

## Configuration

The server loads its environment from `rpg_ai_server/.env`. Common settings include:

| Variable | Purpose |
| --- | --- |
| `UPSTASH_REDIS_REST_URL` | Redis REST endpoint for queue, state, and output storage |
| `UPSTASH_REDIS_REST_TOKEN` | Redis REST authentication token |
| `OPENROUTER_API_KEY` | Primary model provider key |
| `UPSTASH_SEARCH_REST_URL` | Optional game-memory search endpoint |
| `UPSTASH_SEARCH_REST_TOKEN` | Optional game-memory search token |
| `MAX_CONCURRENT_REQUESTS` | Maximum number of requests processed concurrently |
| `REQUEST_TIMEOUT_SECONDS` | Maximum processing time for one request |
| `ROUTER_MAX_PASSES` | Maximum number of conditional tool-routing passes |
| `LOG_LEVEL` | Application log level |

Model names, fallback provider settings, search behavior, and additional loop limits are configurable in the same file. See `rpg_ai_server/.env.example` for the complete list.

## Run modes

The combined API and engine is the recommended local mode:

```bash
python -m uvicorn rpg_ai_server.api:app --port 8000
```

For a split deployment, run one engine process and one API-only process:

```bash
python -m rpg_ai_server.main
python -m uvicorn rpg_ai_server.redis_api:app --port 8000
```

Run exactly one engine for a deployment. The server uses Redis locks to protect game turns, but additional engines can consume extra model calls.

## Repository map

```text
rpg_ai_server/
  agents/       Turn classification, world, tools, mechanics, and story generation
  api.py        Combined gameplay API and engine application
  config/       Environment-driven settings
  engine/       LangGraph and request orchestration
  redis/        Queue, game state, output, and memory integrations
  schemas/      Request, response, and graph-state models
  redis_api.py  API-only application
  main.py       Engine-only entry point
  ARCHITECTURE.md

requirements.txt
REDIS_API.md
WORLD_GENERATOR.md
```

## Documentation

- [Server setup and integration](rpg_ai_server/README.md)
- [Architecture details](rpg_ai_server/ARCHITECTURE.md)
- [Redis API and data contracts](REDIS_API.md)
- [World generator notes](WORLD_GENERATOR.md)
- [Development status](PROGRESS.md)

## Tests

Run the test suite from the repository root with:

```bash
pytest -q
```
