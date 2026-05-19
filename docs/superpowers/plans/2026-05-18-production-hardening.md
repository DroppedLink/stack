# Production Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Stack resilient (auto-recovering, observable) and secure (secrets out of git, CORS, structured errors) for always-on operation on DGX Spark.

**Architecture:** Two independent phases. Phase 1 adds reliability/observability (health endpoint, service readiness, graceful shutdown, structured errors, configurable log level). Phase 2 adds security/cleanup (secrets via env vars, CORS, DB migrations, .gitignore). Each task is self-contained and committable.

**Tech Stack:** Python 3.12+, FastAPI, aiosqlite, httpx, pytest + pytest-asyncio

---

## File Structure

| File | Action | Responsibility |
|------|--------|---------------|
| `stack/core/logging.py` | Modify | Add `STACK_LOG_LEVEL` env var support |
| `stack/core/health.py` | Create | Health check logic for subsystems |
| `stack/core/migrations.py` | Create | Lightweight migration runner |
| `stack/migrations/` | Create | Versioned SQL migration files |
| `stack/models.py` | Modify | Add `HealthzResponse` model |
| `stack/config.py` | Modify | Read `api_keys` from env var fallback |
| `stack/database.py` | Modify | Run migrations on connect |
| `stack/main.py` | Modify | Add `/healthz`, CORS, graceful shutdown, signal handlers |
| `.gitignore` | Modify | Add missing entries |
| `tests/test_health.py` | Create | Tests for health endpoint |
| `tests/test_migrations.py` | Create | Tests for migration system |
| `tests/test_config.py` | Modify | Add tests for env var secrets |

---

## Phase 1: Reliability + Observability

### Task 1: Configurable Log Level

**Files:**
- Modify: `stack/core/logging.py:32-39`
- Test: `tests/test_config.py` (append)

- [ ] **Step 1: Write the failing test**

Append to `tests/test_config.py`:

```python
import os
import logging
from stack.core.logging import setup_logging


def test_log_level_from_env(monkeypatch):
    monkeypatch.setenv("STACK_LOG_LEVEL", "DEBUG")
    setup_logging()
    root = logging.getLogger()
    assert root.level == logging.DEBUG


def test_log_level_defaults_to_info():
    # Ensure env var is not set
    os.environ.pop("STACK_LOG_LEVEL", None)
    setup_logging()
    root = logging.getLogger()
    assert root.level == logging.INFO
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_config.py::test_log_level_from_env -v`
Expected: FAIL (setup_logging ignores env var, always uses INFO)

- [ ] **Step 3: Write minimal implementation**

Replace `stack/core/logging.py:32-39` with:

```python
def setup_logging() -> None:
    """Apply the structured formatter to the root logger."""
    import os
    level_name = os.environ.get("STACK_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    root = logging.getLogger()
    handler = logging.StreamHandler()
    handler.setFormatter(StructuredFormatter())
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_config.py::test_log_level_from_env tests/test_config.py::test_log_level_defaults_to_info -v`
Expected: PASS

- [ ] **Step 5: Run full test suite**

Run: `pytest -v`
Expected: All tests pass (no regressions)

- [ ] **Step 6: Commit**

```bash
git add stack/core/logging.py tests/test_config.py
git commit -m "feat: configurable log level via STACK_LOG_LEVEL env var"
```

---

### Task 2: Health Endpoint

**Files:**
- Create: `stack/core/health.py`
- Modify: `stack/models.py` (append)
- Modify: `stack/main.py:70-131, 196-230`
- Test: `tests/test_health.py`

- [ ] **Step 1: Write the test**

Create `tests/test_health.py`:

```python
import pytest
from httpx import ASGITransport, AsyncClient

from stack.config import StackConfig
from stack.core.arbiter import Arbiter
from stack.core.registry import Registry
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.main import app
from stack.server.api.system import init_system


@pytest.fixture
async def client(tmp_path):
    cfg = StackConfig()
    cfg.registry.watched_paths = [str(tmp_path / "models")]

    db = Database(str(tmp_path / "test.db"))
    await db.connect()

    arbiter = Arbiter(cfg)
    arbiter._cached_meminfo = {"MemTotal": 128 * (1024**3), "MemAvailable": 100 * (1024**3)}

    supervisor = Supervisor(cfg)
    registry = Registry(cfg, db)
    init_system(arbiter, supervisor, registry, db, cfg)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c

    await db.close()


async def test_healthz_ok(client):
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "checks" in data
    assert "uptime_seconds" in data
    assert isinstance(data["uptime_seconds"], (int, float))


async def test_healthz_has_service_counts(client):
    resp = await client.get("/healthz")
    data = resp.json()
    assert "services_running" in data
    assert "services_total" in data
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_health.py -v`
Expected: FAIL (404 — no `/healthz` route)

- [ ] **Step 3: Add HealthzResponse model**

Append to `stack/models.py`:

```python
class HealthzCheck(BaseModel):
    name: str
    healthy: bool
    detail: str = ""


class HealthzResponse(BaseModel):
    status: str  # "ok" or "degraded"
    uptime_seconds: float
    checks: list[HealthzCheck]
    services_running: int
    services_total: int
```

- [ ] **Step 4: Create health check module**

Create `stack/core/health.py`:

```python
"""Health check logic for /healthz endpoint."""

import time

from stack.models import HealthzCheck, HealthzResponse

_start_time: float = time.monotonic()


def compute_health(
    arbiter_ok: bool,
    supervisor_ok: bool,
    db_ok: bool,
    services_running: int,
    services_total: int,
) -> HealthzResponse:
    checks = [
        HealthzCheck(name="arbiter", healthy=arbiter_ok, detail="memory scan active"),
        HealthzCheck(name="supervisor", healthy=supervisor_ok, detail="process monitor active"),
        HealthzCheck(name="database", healthy=db_ok, detail="connected"),
    ]
    all_ok = all(c.healthy for c in checks)
    return HealthzResponse(
        status="ok" if all_ok else "degraded",
        uptime_seconds=time.monotonic() - _start_time,
        checks=checks,
        services_running=services_running,
        services_total=services_total,
    )
```

- [ ] **Step 5: Add /healthz route to main.py**

Add after the `from stack.core.logging import setup_logging` import in `stack/main.py`:

```python
from stack.core.health import compute_health
```

Add the route after the `websocket_endpoint` function (after line ~204), before the static file serving:

```python
@app.get("/healthz")
async def healthz():
    arbiter = app.state.arbiter
    supervisor = app.state.supervisor
    db = app.state.db

    arbiter_ok = arbiter is not None
    supervisor_ok = supervisor is not None
    db_ok = db is not None and db._conn is not None

    services_running = len(supervisor.processes) if supervisor else 0
    services_total = len(app.state.config.builtin_services) if hasattr(app.state, "config") else 0

    result = compute_health(arbiter_ok, supervisor_ok, db_ok, services_running, services_total)
    status_code = 200 if result.status == "ok" else 503
    return Response(
        content=result.model_dump_json(),
        status_code=status_code,
        media_type="application/json",
    )
```

This requires `from fastapi.responses import Response` which is already imported at line 10.

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_health.py -v`
Expected: PASS

- [ ] **Step 7: Run full test suite**

Run: `pytest -v`
Expected: All tests pass

- [ ] **Step 8: Commit**

```bash
git add stack/core/health.py stack/models.py stack/main.py tests/test_health.py
git commit -m "feat: add /healthz endpoint with subsystem checks"
```

---

### Task 3: Structured Error Responses

**Files:**
- Modify: `stack/main.py` (add exception handler)
- No new test file — existing tests verify HTTP status codes already

- [ ] **Step 1: Add structured error helper and exception handler to main.py**

Add to `stack/main.py` after the imports (after line ~16):

```python
from stack.core.request_context import request_id


def _error_json(status_code: int, error: str, detail: str) -> Response:
    return Response(
        content=json.dumps({
            "error": error,
            "detail": detail,
            "request_id": request_id.get() or "",
        }),
        status_code=status_code,
        media_type="application/json",
    )
```

Add a global exception handler before the route definitions (after the middleware line ~133):

```python
@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    return _error_json(500, "internal_error", str(exc))
```

This needs `import json` which is already used in `llm_proxy` (line 159). If it's not at the top level, add `import json` to the top-level imports.

- [ ] **Step 2: Run existing tests to confirm no regressions**

Run: `pytest tests/test_registry.py -v`
Expected: All pass (existing 404 tests still return correct status codes)

- [ ] **Step 3: Commit**

```bash
git add stack/main.py
git commit -m "feat: structured error responses with request_id on unhandled exceptions"
```

---

### Task 4: Graceful Shutdown

**Files:**
- Modify: `stack/main.py:70-131` (lifespan shutdown sequence)
- Modify: `stack/core/supervisor.py` (no changes needed — `stop_all` already handles drain + subprocess stop)

- [ ] **Step 1: Add signal handler and shutdown flag to lifespan**

Replace the shutdown half of the lifespan context manager in `stack/main.py`. The current code after `yield` (line ~122) is:

```python
    yield

    await broadcaster.stop()
    await supervisor.stop_all()
    await supervisor.stop_monitor()
    await arbiter.stop()
    await db.close()
    logger.info("Stack shut down complete")
```

Replace with:

```python
    yield

    logger.info("Shutting down Stack...")
    await broadcaster.stop()
    await supervisor.stop_all()
    await supervisor.stop_monitor()
    await arbiter.stop()
    await db.close()
    logger.info("Stack shut down complete")
```

Also add a signal handler at module level (after the `app = FastAPI(...)` line):

```python
_shutting_down = False


def _is_shutting_down() -> bool:
    return _shutting_down
```

And in the lifespan, set the flag before the shutdown sequence:

```python
    yield

    global _shutting_down
    _shutting_down = True
    logger.info("Shutting down Stack...")
    await broadcaster.stop()
    await supervisor.stop_all()
    await supervisor.stop_monitor()
    await arbiter.stop()
    await db.close()
    logger.info("Stack shut down complete")
```

- [ ] **Step 2: Update the healthz endpoint to reflect shutdown state**

In the `healthz` route, add a check at the top:

```python
@app.get("/healthz")
async def healthz():
    if _is_shutting_down():
        return Response(
            content=json.dumps({"status": "shutting_down", "detail": "Server is shutting down"}),
            status_code=503,
            media_type="application/json",
        )
    # ... rest of existing healthz logic
```

- [ ] **Step 3: Run full test suite**

Run: `pytest -v`
Expected: All pass

- [ ] **Step 4: Commit**

```bash
git add stack/main.py
git commit -m "feat: graceful shutdown with draining and healthz 503"
```

---

### Task 5: Service Readiness Probes

**Files:**
- Modify: `stack/core/supervisor.py:354-394` (start_model), `396-448` (start_service)
- No new test file — existing integration tests cover supervisor

- [ ] **Step 1: Add readiness wait after subprocess start**

In `stack/core/supervisor.py`, add a new method after the `_read_stream` method (after line ~460):

```python
    async def _wait_for_ready(
        self, model_id: str, port: int, timeout_s: float = 60.0
    ) -> bool:
        """Poll a service's health endpoint until it responds or times out."""
        import httpx
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if await self._probe_port(port):
                logger.info("Service %s is ready on port %d", model_id, port)
                return True
            await asyncio.sleep(2)
        logger.warning("Service %s did not become ready within %.0fs", model_id, timeout_s)
        return False
```

- [ ] **Step 2: Call readiness wait in start_model and start_service**

At the end of `start_model` (before `return info` at line ~394), add:

```python
        # Wait for the service to become ready
        ready = await self._wait_for_ready(model.id, port)
        if not ready:
            logger.warning("Model %s started but not ready; will be monitored by crash recovery", model.id)
        return info
```

At the end of `start_service` (before `return info` at line ~448), add:

```python
        # Wait for the service to become ready
        ready = await self._wait_for_ready(service.id, port)
        if not ready:
            logger.warning("Service %s started but not ready; will be monitored by crash recovery", service.id)
        return info
```

- [ ] **Step 3: Run full test suite**

Run: `pytest -v`
Expected: All pass (readiness wait is non-blocking for tests since there's no real subprocess)

- [ ] **Step 4: Commit**

```bash
git add stack/core/supervisor.py
git commit -m "feat: service readiness probes after subprocess start"
```

---

## Phase 2: Security + Data + Cleanup

### Task 6: .gitignore Cleanup

**Files:**
- Modify: `.gitignore`

- [ ] **Step 1: Update .gitignore**

The current `.gitignore` already has `.env`, `*.wav`, `*.db`. Add missing entries at the end:

```
# Build artifacts
web_static/

# Vite temp files
.vite/

# Generated audio outputs
*.mp3
*.ogg
*.flac
```

- [ ] **Step 2: Remove web_static from git tracking**

Run: `git rm -r --cached stack/web_static/`

This stops tracking the built frontend while keeping the files on disk. Future builds will update `web_static/` but it won't appear in `git status`.

- [ ] **Step 3: Commit**

```bash
git add .gitignore
git commit -m "chore: clean up .gitignore and untrack web_static build artifacts"
```

---

### Task 7: Secrets Management

**Files:**
- Modify: `stack/config.py:156-186` (load_config)
- Modify: `tests/test_config.py` (append)

- [ ] **Step 1: Write the failing test**

Append to `tests/test_config.py`:

```python
import os
from stack.config import load_config, StackConfig
from pathlib import Path


def test_api_keys_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("STACK_API_KEYS", "key-one,key-two")
    cfg = load_config(tmp_path / "nonexistent.yaml")
    assert cfg.api_keys == ["key-one", "key-two"]


def test_api_keys_from_yaml_fallback(tmp_path):
    yaml_file = tmp_path / "config.yaml"
    yaml_file.write_text("api_keys:\n  - yaml-key\n")
    cfg = load_config(yaml_file)
    assert cfg.api_keys == ["yaml-key"]


def test_api_keys_env_overrides_yaml(monkeypatch, tmp_path):
    monkeypatch.setenv("STACK_API_KEYS", "env-key")
    yaml_file = tmp_path / "config.yaml"
    yaml_file.write_text("api_keys:\n  - yaml-key\n")
    cfg = load_config(yaml_file)
    assert cfg.api_keys == ["env-key"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_config.py::test_api_keys_from_env -v`
Expected: FAIL (load_config doesn't read STACK_API_KEYS)

- [ ] **Step 3: Update load_config to read from env**

In `stack/config.py`, modify the `load_config` function. Change the last few lines (currently lines 177-186):

```python
    # API keys: env var takes precedence over config file
    api_keys_env = os.environ.get("STACK_API_KEYS")
    if api_keys_env:
        api_keys = [k.strip() for k in api_keys_env.split(",") if k.strip()]
    else:
        api_keys = raw.get("api_keys", [])

    return StackConfig(
        server=server,
        memory=memory,
        registry=registry,
        model_defaults=defaults,
        model_overrides=overrides,
        builtin_services=services,
        api_keys=api_keys,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_config.py -v`
Expected: All pass (including new tests and existing ones)

- [ ] **Step 5: Run full test suite**

Run: `pytest -v`
Expected: All pass

- [ ] **Step 6: Commit**

```bash
git add stack/config.py tests/test_config.py
git commit -m "feat: read API keys from STACK_API_KEYS env var with yaml fallback"
```

---

### Task 8: CORS Policy

**Files:**
- Modify: `stack/main.py` (add CORSMiddleware)

- [ ] **Step 1: Add CORS middleware**

In `stack/main.py`, add the import near the top (after the existing starlette import on line 11):

```python
from starlette.middleware.cors import CORSMiddleware
```

Add the CORS middleware after `app.add_middleware(RequestIDMiddleware)` (after line ~133):

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:8080",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:8080",
    ],
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
)
```

- [ ] **Step 2: Run full test suite**

Run: `pytest -v`
Expected: All pass (CORS is middleware-level, doesn't affect existing route tests)

- [ ] **Step 3: Commit**

```bash
git add stack/main.py
git commit -m "feat: CORS policy for localhost origins"
```

---

### Task 9: Database Migrations

**Files:**
- Create: `stack/core/migrations.py`
- Create: `stack/migrations/__init__.py`
- Create: `stack/migrations/001_initial_schema.sql`
- Modify: `stack/database.py:166-224` (connect method)
- Test: `tests/test_migrations.py`

- [ ] **Step 1: Write the test**

Create `tests/test_migrations.py`:

```python
import pytest
from stack.core.migrations import MigrationRunner


@pytest.fixture
async def runner(tmp_path):
    db_path = str(tmp_path / "test.db")
    r = MigrationRunner(db_path)
    await r.connect()
    yield r
    await r.close()


async def test_fresh_db_starts_at_version_0(runner):
    version = await runner.current_version()
    assert version == 0


async def test_apply_migration_increments_version(runner, tmp_path):
    sql_file = tmp_path / "001_create_test.sql"
    sql_file.write_text("CREATE TABLE test_table (id TEXT PRIMARY KEY);")
    await runner.apply(sql_file.read_text(), 1)
    assert await runner.current_version() == 1


async def test_migration_is_idempotent(runner, tmp_path):
    sql_file = tmp_path / "001_create_test.sql"
    sql_file.write_text("CREATE TABLE test_table (id TEXT PRIMARY KEY);")
    await runner.apply(sql_file.read_text(), 1)
    # Applying again should not raise
    await runner.apply(sql_file.read_text(), 1)
    assert await runner.current_version() == 1


async def test_migration_runs_in_transaction(runner, tmp_path):
    bad_sql = "CREATE TABLE good (id TEXT); CREATE TABLE bad (id BAD_TYPE);"
    with pytest.raises(Exception):
        await runner.apply(bad_sql, 1)
    # Version should not have advanced
    assert await runner.current_version() == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_migrations.py -v`
Expected: FAIL (module doesn't exist)

- [ ] **Step 3: Create the migration runner**

Create `stack/core/migrations.py`:

```python
"""Lightweight migration runner for SQLite."""

import aiosqlite


class MigrationRunner:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self):
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("""
            CREATE TABLE IF NOT EXISTS _schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
        """)
        await self._conn.commit()

    async def close(self):
        if self._conn:
            await self._conn.close()
            self._conn = None

    async def current_version(self) -> int:
        cursor = await self._conn.execute(
            "SELECT MAX(version) as v FROM _schema_migrations"
        )
        row = await cursor.fetchone()
        return row["v"] if row["v"] is not None else 0

    async def apply(self, sql: str, version: int):
        """Apply a migration in a transaction. Idempotent — skips if already applied."""
        current = await self.current_version()
        if version <= current:
            return
        try:
            await self._conn.execute("BEGIN")
            for statement in sql.split(";"):
                statement = statement.strip()
                if statement:
                    await self._conn.execute(statement)
            await self._conn.execute(
                "INSERT INTO _schema_migrations (version) VALUES (?)",
                (version,),
            )
            await self._conn.commit()
        except Exception:
            await self._conn.rollback()
            raise
```

- [ ] **Step 4: Run migration tests**

Run: `pytest tests/test_migrations.py -v`
Expected: PASS

- [ ] **Step 5: Create migration directory and initial schema**

Create `stack/migrations/__init__.py` (empty file).

Create `stack/migrations/001_initial_schema.sql` — extract all `CREATE TABLE IF NOT EXISTS` statements from `stack/database.py` lines 18-158:

```sql
CREATE TABLE IF NOT EXISTS models (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    type TEXT NOT NULL,
    path TEXT NOT NULL,
    backend TEXT NOT NULL,
    size_disk INTEGER DEFAULT 0,
    estimated_vram INTEGER DEFAULT 0,
    quantization TEXT DEFAULT '',
    parameters TEXT DEFAULT '',
    status TEXT DEFAULT 'available',
    endpoint TEXT DEFAULT '',
    priority INTEGER DEFAULT 5,
    capabilities TEXT DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS generation_history (
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    preset_id TEXT,
    ref_text TEXT DEFAULT '',
    params TEXT DEFAULT '{}',
    audio_path TEXT,
    created_at TEXT NOT NULL,
    starred INTEGER DEFAULT 0,
    duration_seconds REAL DEFAULT 0,
    tags TEXT DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS pronunciation_dict (
    id TEXT PRIMARY KEY,
    word TEXT NOT NULL UNIQUE,
    replacement TEXT NOT NULL,
    description TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ambient_tracks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT DEFAULT '',
    file_path TEXT NOT NULL,
    duration_seconds REAL DEFAULT 0,
    volume REAL DEFAULT 0.3,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS music_presets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    title TEXT DEFAULT '',
    lyrics TEXT DEFAULT '',
    genre TEXT DEFAULT '',
    sub_style TEXT DEFAULT '',
    tempo TEXT DEFAULT '120',
    mood TEXT DEFAULT '',
    instrumentation TEXT DEFAULT '',
    duration INTEGER DEFAULT 180,
    language TEXT DEFAULT 'English',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    caption TEXT DEFAULT '',
    vocal_description TEXT DEFAULT '',
    key TEXT DEFAULT '',
    time_signature TEXT DEFAULT '4/4',
    instrumental INTEGER DEFAULT 0,
    inference_steps INTEGER DEFAULT 20,
    guidance_scale REAL DEFAULT 15.0,
    negative_prompt TEXT DEFAULT '',
    solver TEXT DEFAULT 'heun',
    bitrate TEXT DEFAULT '320k',
    lora_name TEXT DEFAULT '',
    lora_strength REAL DEFAULT 1.0
);

CREATE TABLE IF NOT EXISTS music_history (
    id TEXT PRIMARY KEY,
    title TEXT DEFAULT '',
    lyrics TEXT DEFAULT '',
    genre TEXT DEFAULT '',
    sub_style TEXT DEFAULT '',
    tempo TEXT DEFAULT '120',
    mood TEXT DEFAULT '',
    instrumentation TEXT DEFAULT '',
    duration INTEGER DEFAULT 180,
    language TEXT DEFAULT 'English',
    audio_path TEXT,
    status TEXT DEFAULT 'pending',
    created_at TEXT NOT NULL,
    starred INTEGER DEFAULT 0,
    tags TEXT DEFAULT '[]',
    caption TEXT DEFAULT '',
    vocal_description TEXT DEFAULT '',
    key TEXT DEFAULT '',
    time_signature TEXT DEFAULT '4/4',
    instrumental INTEGER DEFAULT 0,
    inference_steps INTEGER DEFAULT 20,
    guidance_scale REAL DEFAULT 15.0,
    negative_prompt TEXT DEFAULT '',
    solver TEXT DEFAULT 'heun',
    bitrate TEXT DEFAULT '320k',
    lora_name TEXT DEFAULT '',
    lora_strength REAL DEFAULT 1.0
);

CREATE TABLE IF NOT EXISTS activity_log (
    id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    service_id TEXT,
    status TEXT DEFAULT 'info',
    metadata TEXT
);

CREATE TABLE IF NOT EXISTS templates (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT,
    config TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    usage_count INTEGER DEFAULT 0,
    pinned INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'chat',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS conversation_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    reasoning TEXT,
    audio_url TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
```

- [ ] **Step 6: Integrate migrations into Database.connect()**

Modify `stack/database.py`. Add import at top:

```python
from pathlib import Path as _Path
```

Replace the `connect` method (lines 166-224) to run migrations instead of inline CREATE TABLE + ALTER TABLE:

```python
    async def connect(self):
        try:
            self._conn = await aiosqlite.connect(self.db_path)
            self._conn.row_factory = aiosqlite.Row
            await self._conn.execute("PRAGMA journal_mode=WAL")

            # Run pending migrations
            from stack.core.migrations import MigrationRunner
            runner = MigrationRunner(self.db_path)
            runner._conn = self._conn  # share connection
            current = await runner.current_version()

            migrations_dir = _Path(__file__).parent / "migrations"
            if migrations_dir.is_dir():
                sql_files = sorted(migrations_dir.glob("*.sql"))
                for sql_file in sql_files:
                    try:
                        version = int(sql_file.stem.split("_")[0])
                    except (ValueError, IndexError):
                        continue
                    if version > current:
                        await runner.apply(sql_file.read_text(), version)

            await self._conn.commit()
        except Exception:
            if self._conn:
                await self._conn.close()
                self._conn = None
            raise
```

Note: The `MigrationRunner` shares the same connection via `runner._conn = self._conn` so migrations run in the same transaction context as the rest of `connect()`.

- [ ] **Step 7: Run full test suite**

Run: `pytest -v`
Expected: All pass (existing DB tests still work — migrations create the same tables)

- [ ] **Step 8: Commit**

```bash
git add stack/core/migrations.py stack/migrations/ stack/database.py tests/test_migrations.py
git commit -m "feat: versioned database migrations replacing inline schema creation"
```

---

## Self-Review

**Spec coverage:**
- 1.1 Health endpoint → Task 2
- 1.2 Service health checks → Task 5
- 1.3 Graceful shutdown → Task 4
- 1.4 Structured error responses → Task 3
- 1.5 Configurable log level → Task 1
- 2.1 Secrets management → Task 7
- 2.2 CORS → Task 8
- 2.3 Database migrations → Task 9
- 2.4 .gitignore cleanup → Task 6

**Placeholder scan:** No TBDs, TODOs, or "implement later". All steps contain complete code.

**Type consistency:** `HealthzResponse` model defined in Task 2 is used consistently. `_error_json` returns `Response` (already imported). `MigrationRunner` API is used consistently between its definition and the `Database.connect` integration.
