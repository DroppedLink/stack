import json
import logging
import posixpath
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import RedirectResponse, Response, StreamingResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware

from stack.config import load_config
from stack.core.arbiter import Arbiter
from stack.core.health import compute_health
from stack.core.logging import setup_logging
from stack.core.registry import Registry
from stack.core.request_context import request_id
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.server.api.auth import init_auth
from stack.server.api.system import router as system_router, system_status
from stack.server.api.services import router as services_router, _register_services
from stack.server.api.voice import router as voice_router, init_voice
from stack.server.api.voice_presets import router as voice_presets_router, _voices_dir
from stack.server.api.voice_history import router as voice_history_router
from stack.server.api.voice_batch import router as voice_batch_router
from stack.server.api.voice_api import init_voice_api, router as voice_api_router
from stack.server.api.music import router as music_router, init_music, _start_scheduled_checker
from stack.server.api.music_api import init_music_api, router as music_api_router
from stack.server.api.image import router as image_router, init_image, _start_scheduled_checker as _start_image_scheduled_checker
from stack.server.api.image_api import init_image_api, router as image_api_router
from stack.server.api.templates import router as templates_router, init_templates
from stack.server.api.conversations import router as conversations_router, init_conversations
from stack.server.api.help import help_endpoint
try:
    from stack.server.api.metrics import router as metrics_router, init_metrics
    _METRICS_AVAILABLE = True
except ImportError:
    _METRICS_AVAILABLE = False
    metrics_router = None
    init_metrics = None
from stack.server.ws.handler import ConnectionManager, StateBroadcaster

logger = logging.getLogger("stack")

_shutting_down = False


def _is_shutting_down() -> bool:
    return _shutting_down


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


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Middleware that attaches a request ID to every HTTP request/response.

    - Generates a short UUID if no X-Request-ID header is present
    - Stores it in the request_id ContextVar for structured logging
    - Returns it as X-Request-ID on every response
    - Logs request start/end with method, path, status, and duration
    """

    async def dispatch(self, request: Request, call_next):
        # Skip WebSocket and static file noise
        if request.url.path.startswith("/ws") or request.url.path.startswith("/assets"):
            return await call_next(request)

        req_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        request_id.set(req_id)

        start = time.monotonic()
        logger.info("--> %s %s", request.method, request.url.path)

        try:
            response = await call_next(request)

            elapsed_ms = (time.monotonic() - start) * 1000
            logger.info(
                "<-- %s %s %d %.1fms",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
            )

            response.headers["X-Request-ID"] = req_id
            return response
        finally:
            # Always clear context, even if an exception occurs
            request_id.set(None)


@asynccontextmanager
async def lifespan(app: FastAPI):
    config = load_config()
    db = Database()
    await db.connect()

    arbiter = Arbiter(config)
    await arbiter.start()

    supervisor = Supervisor(config)
    await supervisor.start_monitor()

    registry = Registry(config, db)
    # init_system removed - dependencies now handled via Depends()
    # init_services removed - now using dependency injection in endpoints

    # Wire db into supervisor for reconciliation and crash recovery

    # Wire db into supervisor for reconciliation and crash recovery
    supervisor.set_db(db)
    await supervisor.reconcile()

    init_voice(supervisor, config, db, arbiter)
    init_music(supervisor, config, db, arbiter)
    await _start_scheduled_checker()
    init_image(supervisor, config, db, arbiter)
    await _start_image_scheduled_checker()
    init_templates(db)
    init_conversations(db)
    init_voice_api(supervisor, db, _voices_dir(), config, arbiter)
    init_music_api(supervisor, db, config, arbiter)
    init_image_api(supervisor, db, config, arbiter)
    init_auth(config.api_keys)
    if init_metrics:
        init_metrics(supervisor, db, arbiter)

    app.state.arbiter = arbiter
    app.state.supervisor = supervisor
    app.state.registry = registry
    app.state.db = db
    app.state.config = config

    manager = ConnectionManager()
    broadcaster = StateBroadcaster(manager)
    app.state.ws_manager = manager
    app.state.broadcaster = broadcaster

    async def state_provider():
        # Call the endpoint coroutine directly with explicit instances —
        # FastAPI's Depends() defaults are only resolved through the request
        # pipeline, so they must be supplied here.
        status = await system_status(db=db, arbiter=arbiter, supervisor=supervisor)
        payload = status.model_dump()
        # Include full model list so the frontend doesn't need to poll
        try:
            models = await db.list_models()
            payload["models"] = [m.model_dump() for m in models]
        except Exception:
            pass
        return payload

    await broadcaster.start(state_provider)

    logger.info("Running initial model scan...")
    discovered = await registry.scan_all()
    logger.info("Discovered %d models", len(discovered))

    logger.info("Registering builtin services...")
    await _register_services(config, db)
    logger.info("Registered %d services", len(config.builtin_services))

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


app = FastAPI(title="Stack", version="0.1.0", lifespan=lifespan)
app.add_middleware(RequestIDMiddleware)

# Load CORS origins from config so they take effect at middleware creation time
_cors_cfg = load_config()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_cfg.server.cors_origins,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
    expose_headers=["X-Request-ID", "X-Sample-Rate", "X-Duration"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    return _error_json(500, "internal_error", str(exc))


app.include_router(system_router, prefix="/api/v1")
app.include_router(services_router, prefix="/api/v1")
app.include_router(voice_router, prefix="/api/v1")
app.include_router(voice_presets_router, prefix="/api/v1")
app.include_router(voice_history_router, prefix="/api/v1")
app.include_router(voice_batch_router, prefix="/api/v1")
app.include_router(music_router, prefix="/api/v1")
app.include_router(music_api_router)
app.include_router(image_router, prefix="/api/v1")
app.include_router(image_api_router)
app.include_router(templates_router, prefix="/api/v1")
app.include_router(conversations_router, prefix="/api/v1")
app.include_router(voice_api_router)
if metrics_router:
    app.include_router(metrics_router, prefix="/api/v1")

# LLM proxy — forwards /api/v1/llm/* to the LLM proxy on port 8000
_LLM_PROXY_URL = "http://127.0.0.1:8000"
_llm_client: httpx.AsyncClient | None = None
_llm_model_id: str | None = None


async def _get_served_model() -> str | None:
    """The model id vLLM actually serves (cached), used to translate a client's
    'default'/empty model so OpenAI-style chat works without knowing the id."""
    global _llm_model_id
    if _llm_model_id:
        return _llm_model_id
    try:
        resp = await _llm_client.get("/v1/models", timeout=10)
        data = resp.json().get("data", [])
        if data:
            _llm_model_id = data[0].get("id")
    except Exception:
        pass
    return _llm_model_id


@app.api_route("/api/v1/llm/{path:path}", methods=["GET", "POST", "OPTIONS"])
async def llm_proxy(request: Request, path: str):
    # Security: never expose the LLM proxy's request log (prompt/response
    # previews) through the public app. The proxy's /requests endpoint is
    # unauthenticated; a generic 404 avoids confirming it exists. Normalize the
    # same way the httpx forwarder will (it collapses dot-segments) so a crafted
    # path like "v1/../requests" cannot slip past this guard.
    if posixpath.normpath("/" + path).lstrip("/") == "requests":
        return _error_json(404, "not_found", "Not found")
    global _llm_client
    if _llm_client is None:
        _llm_client = httpx.AsyncClient(
            base_url=_LLM_PROXY_URL,
            timeout=httpx.Timeout(300.0, connect=30.0),
        )
    target_url = f"/{path}"
    headers = {k: v for k, v in request.headers.items() if k.lower() not in ("host",)}
    body = await request.body()
    is_stream = False
    if body:
        try:
            parsed = json.loads(body)
        except (json.JSONDecodeError, TypeError):
            parsed = None
        if isinstance(parsed, dict):
            is_stream = parsed.get("stream", False)
            # vLLM only knows its real model id; translate a "default"/empty
            # model so the dashboard (and any OpenAI client) can chat.
            if parsed.get("model") in (None, "", "default"):
                served = await _get_served_model()
                if served:
                    parsed["model"] = served
                    body = json.dumps(parsed).encode("utf-8")
                    # Body changed — drop content-length so httpx recomputes it.
                    headers = {k: v for k, v in headers.items() if k.lower() != "content-length"}

    try:
        if is_stream:
            req = _llm_client.build_request(
                method=request.method, url=target_url, headers=headers, content=body,
            )
            resp = await _llm_client.send(req, stream=True)

            async def generate():
                try:
                    async for chunk in resp.aiter_bytes():
                        yield chunk
                finally:
                    await resp.aclose()

            return StreamingResponse(
                generate(),
                status_code=resp.status_code,
                media_type=resp.headers.get("content-type", "text/event-stream"),
            )
        else:
            resp = await _llm_client.request(
                method=request.method, url=target_url, headers=headers, content=body,
            )
            return Response(
                content=resp.content,
                status_code=resp.status_code,
                headers={k: v for k, v in resp.headers.items() if k.lower() not in ("transfer-encoding",)},
            )
    except httpx.ConnectError:
        return Response(content="LLM proxy unavailable", status_code=502)
    except httpx.TimeoutException:
        return Response(content="LLM proxy timeout", status_code=504)
@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    # Validate Origin header to prevent CSRF attacks. A request whose Origin is
    # in the allowlist is a trusted same-origin dashboard client; the allowlist
    # check is its guard (matching the unauthenticated dashboard REST routes).
    origin = ws.headers.get("origin")
    origin_trusted = False
    if origin:
        allowed_origins = _cors_cfg.server.cors_origins
        for allowed in allowed_origins:
            if allowed == "*" or origin == allowed:
                origin_trusted = True
                break
        if not origin_trusted:
            await ws.close(code=1008, reason="Invalid Origin")
            return

    # Accept connection first (required for token extraction)
    await ws.accept()

    # Extract API key from query params or header
    api_key = ws.query_params.get("api_key", "")
    if not api_key:
        # Try Authorization header
        auth_header = ws.headers.get("authorization", "")
        if auth_header.startswith("Bearer "):
            api_key = auth_header[7:]

    # Require a key only for non-browser clients (no/untrusted Origin). The
    # dashboard opens wss://.../ws with no key — browsers can't set WS headers —
    # and is trusted via its allowlisted Origin above. Without this carve-out the
    # server closes every dashboard socket with 1008, causing a reconnect loop
    # (the blinking connection indicator).
    from stack.server.api.auth import _valid_keys, key_is_valid
    if _valid_keys and not origin_trusted:
        if not api_key:
            await ws.close(code=1008, reason="API key required")
            return
        if not key_is_valid(api_key):
            await ws.close(code=1008, reason="Invalid API key")
            return

    manager = ws.app.state.ws_manager
    await manager.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(ws)


@app.get("/healthz")
async def healthz():
    if _is_shutting_down():
        return Response(
            content=json.dumps({"status": "shutting_down", "detail": "Server is shutting down"}),
            status_code=503,
            media_type="application/json",
        )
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


# Machine-readable help page for AI agents (must be before static mount)
app.get("/help", include_in_schema=False)(help_endpoint)

# Serve built frontend if it exists
_web_dir = Path(__file__).resolve().parent / "web_static"
if _web_dir.is_dir():
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=str(_web_dir), html=True), name="web")
else:
    @app.get("/")
    async def root():
        return RedirectResponse(url="/api/v1/system/status")


def main():
    setup_logging()
    config = load_config()
    uvicorn.run(
        "stack.main:app",
        host=config.server.host,
        port=config.server.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
