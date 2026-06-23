# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with this repository.

## Project Overview

Stack is an AI Model Control Plane for NVIDIA DGX Spark (128GB unified memory, ARM64). It orchestrates multiple AI backends (LLM, image, voice, music) through a unified FastAPI dashboard with real-time WebSocket updates.

## Commands

**Backend:** Must run from project root (where `config.yaml` lives).
```bash
python -m stack.main          # Run server (port 8080)
```

**Frontend:**
```bash
cd web && npm run dev         # Dev server with proxy to :8080
cd web && npm run build       # Build to stack/web_static/
```

**Tests:**
```bash
pytest                        # Run all tests
pytest tests/test_arbiter.py  # Run single test file
pytest -k "test_name"         # Run single test
```

Tests use `pytest-asyncio` with `asyncio_mode = "auto"` — async test functions work without decorators.

## Architecture

### Backend (`stack/`)

**Startup flow** (`main.py` lifespan): Config → Database → Arbiter → Supervisor → Registry → API init → WebSocket broadcaster → Model scan → Service registration.

**Core modules** (`stack/core/`):
- **Arbiter** — Memory manager. Reads `/proc/meminfo` (unified memory, not nvidia-smi) to compute available pool and prevent OOM when launching models.
- **Supervisor** — Process lifecycle manager. Tracks service processes, handles crash recovery with restart policies, reconciles DB state on startup. Includes readiness probes and port zombie reaping.
- **Registry** — Auto-discovers models by scanning watched paths from config.yaml.
- **Health** — `/healthz` endpoint checking arbiter, supervisor, and database subsystems. Returns 503 during shutdown.
- **Profiles** — Backend-specific launch profiles (vLLM, llama.cpp, diffusers, etc.) that compute memory requirements and CLI args.

Data access goes through the single `Database` class (`stack/database.py`, aiosqlite), injected into routers via `Depends(get_db)`. (An earlier per-domain `stack/core/repositories/` layer was scaffolded but never wired up and has been removed.)

**API layer** (`stack/server/api/`): FastAPI routers using dependency injection via `stack/server/dependencies.py`. Each router declares its dependencies via FastAPI's `Depends()` for testability and clarity. Key routers:
- `system.py` — System status, memory, model info (uses DI)
- `services.py` — Start/stop services, status queries (uses DI)
- `voice.py` — TTS generation, voice management (legacy init pattern)
- `music.py` — Music generation, LoRA management (legacy init pattern)
- `llm_proxy.py` — Reverse proxy to vLLM on port 8000 (handles SSE streaming)
- `voice_api.py` — External API with key-based auth

**Dependency Injection** (`stack/server/dependencies.py`): Provides dependency functions like `get_db()`, `get_arbiter()`, `get_supervisor()`, `get_config()`. Replaces the global state pattern for better testability.

**Runners** (`stack/runners/`): Subprocess wrappers for each AI backend (vLLM, F5-TTS, Whisper, ACE-Step). Each is a standalone HTTP server that the supervisor manages as a child process.

**Database** (`database.py`): aiosqlite (SQLite async). Persists service state, conversations, and voice metadata in `stack.db`. Schema managed via versioned migrations in `stack/migrations/` (see `stack/core/migrations.py`).

### Frontend (`web/`)

React 18 + TypeScript + Vite + Tailwind CSS. Dev server proxies `/api` and `/ws` to backend at `:8080`. Build output goes directly to `stack/web_static/` which FastAPI serves as static files.

Key files: `App.tsx` (routing), `api.ts` (REST client), `hooks.ts` (WebSocket hook), `views/` (page components).

### WebSocket

`StateBroadcaster` polls system status and pushes to all connected clients. Frontend uses a `useWebSocket` hook for real-time dashboard updates.

## Configuration

`config.yaml` defines server settings, memory reservation, model registry paths, per-model overrides, and service definitions (each with runner, port, VRAM estimate, capabilities, and env vars). API keys can be set via `STACK_API_KEYS` env var (comma-separated, takes precedence over config.yaml). Log level via `STACK_LOG_LEVEL` (default INFO).

## Conventions

- All API routes are async. Database access uses aiosqlite.
- Services are processes managed by the Supervisor — they are NOT threads or in-process tasks.
- The LLM proxy (`/api/v1/llm/*`) forwards to a separate vLLM instance on port 8000, handling both regular and SSE streaming responses.
- Frontend builds go to `stack/web_static/` (untracked in git — rebuild with `cd web && npm run build`).
- Unhandled exceptions return structured JSON: `{"error", "detail", "request_id"}`.
- The supervisor kills orphaned processes holding a service port before starting a new instance (zombie reaping).

## Dependency Injection Pattern

The codebase is migrating from global module-level state to FastAPI dependency injection:

**Pattern:**
```python
from fastapi import Depends
from stack.server.dependencies import get_db, get_supervisor

@router.get("/endpoint")
async def my_endpoint(
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
):
    # Use db and supervisor
    pass
```

**Completed:** `system.py`, `services.py`, `conversations.py`, `templates.py`  
**Remaining (legacy `init_*()` globals):** `voice.py`, `voice_history.py`, `voice_batch.py`, `music.py`, `image.py`, and the external `*_api.py` routers. Note `music.py`/`image.py` run background scheduler tasks that touch `_db`/`_supervisor` outside request scope — those must read singletons from `app.state` (Depends only works inside request handlers), so they're the last/trickiest to migrate.

To migrate a router:
1. Add dependency imports from `stack.server.dependencies`
2. Update endpoint signatures to use `Depends()`
3. Remove module-level globals (`_db`, `_supervisor`, etc.)
4. Remove or simplify `init_*()` function
5. Update `main.py` if needed
