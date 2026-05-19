# Production Hardening Design

## Context

Stack is a single-user, always-on AI control plane running on DGX Spark (local-only access). It needs to be resilient — recovering cleanly from failures, observable when something goes wrong, and secure enough that secrets aren't in git.

## Phase 1: Reliability + Observability

### 1.1 Health Endpoint

Add `GET /healthz` that returns:
- `status`: "ok" or "degraded"
- `uptime_seconds`: since startup
- `checks`: arbiter (memory scan running), supervisor (monitor active), database (connected)
- `services`: count of running vs total services

Returns 200 if all checks pass, 503 if any critical check fails. Intended for systemd watchdog or manual checks.

### 1.2 Service Health Checks

Currently the supervisor marks a service "running" when the subprocess starts. Add a readiness probe:

- After subprocess start, poll the service's HTTP endpoint (its configured `port`) with a short timeout
- Only mark "running" once it responds 2xx
- If it doesn't respond within a startup timeout (default 120s for LLMs, 30s for others), mark "failed_to_start"
- Existing crash recovery continues to work — this adds the initial readiness gate

Each service config gets an optional `health_path` (default `/health`) and `startup_timeout_s` (default 60).

### 1.3 Graceful Shutdown

Replace the current `lifespan` shutdown sequence with ordered draining:

1. Stop accepting new WebSocket connections
2. Set a "shutting down" flag that returns 503 from `/healthz` and rejects new service start requests
3. Wait up to 5 seconds for in-flight HTTP requests (using a counter)
4. Stop all managed subprocesses (existing `supervisor.stop_all()`)
5. Close database

Register signal handlers for SIGTERM/SIGINT to trigger this path cleanly.

### 1.4 Structured Error Responses

All API error responses use a consistent JSON shape:

```json
{
  "error": "not_found",
  "detail": "Service 'foo' not found",
  "request_id": "abc123def456"
}
```

Add a shared `error_response()` helper and update existing error paths in the API routers to use it.

### 1.5 Configurable Log Level

Add `STACK_LOG_LEVEL` env var support. Default remains INFO. The `setup_logging()` call in `stack/core/logging.py` reads this before configuring the root logger.

## Phase 2: Security + Data + Cleanup

### 2.1 Secrets Management

- Move `api_keys` out of `config.yaml` into `.env` as `STACK_API_KEYS=key1,key2`
- Config loader checks env var first, falls back to config.yaml value
- `.env` stays in `.gitignore`

### 2.2 CORS Policy

Add Starlette CORSMiddleware allowing:
- Origins: `localhost`, `127.0.0.1`, and the DGX Spark's LAN IP
- Methods: GET, POST, PUT, DELETE, OPTIONS
- Headers: Content-Type, Authorization, X-Request-ID

### 2.3 Database Migrations

Add a lightweight migration system:
- `stack/migrations/` directory with versioned SQL files: `001_initial.sql`, `002_add_column.sql`, etc.
- On startup, `Database.connect()` reads current version from a `_meta` table and runs any pending migrations in order
- Each migration runs in a transaction
- No external tooling required — stays self-contained

### 2.4 .gitignore Cleanup

Add entries for:
- `stack.db`
- `*.wav`, `*.mp3` generation outputs
- `.env`
- `.vite/`
- `web_static/` (built frontend)

Remove the committed `web_static/` contents from tracking. Build step becomes part of deployment.

## Implementation Order

Phase 1 items have no dependencies on each other and can be implemented in any order. Suggested sequence:
1. Configurable log level (smallest change, immediate visibility for debugging the rest)
2. Health endpoint (needed to verify other changes)
3. Structured error responses (improves debugging for health check and shutdown work)
4. Service health checks
5. Graceful shutdown

Phase 2 items are also independent:
1. .gitignore cleanup (quick, prevents accidents)
2. Secrets management
3. CORS
4. Database migrations (most involved, touches startup flow)
