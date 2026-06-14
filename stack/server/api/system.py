# stack/server/api/system.py
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, HTTPException, Query, Depends
from fastapi.responses import HTMLResponse

logger = logging.getLogger("stack.system")

from stack.config import StackConfig, config_to_dict, save_config, load_config
from stack.core.arbiter import Arbiter
from stack.core.registry import Registry
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.models import (
    ActivityEntry,
    ConfigResponse,
    ConfigUpdateRequest,
    EvaluateRequest,
    EvaluateResponse,
    ExecuteRequest,
    ModelInfo,
    ModelStatus,
    PlanRequest,
    PlanResponse,
    RequestLogEntry,
    RunningModel,
    ServiceHealthCheck,
    SystemHealthResponse,
    SystemStatus,
    VllmStats,
    Capabilities,
    HardwareInfo,
)
from stack.server.api.services import _get_builtin_service as _get_builtin_service_from_config
from stack.server.dependencies import (
    get_db,
    get_arbiter,
    get_supervisor,
    get_registry,
    get_config,
    get_model_repository,
    get_conversation_repository,
)

router = APIRouter()

# Keep cache globals as they're module-level state
_health_cache: SystemHealthResponse | None = None
_health_cache_ts: float = 0
_HEALTH_CACHE_TTL = 10.0

_pending_plans: dict[str, dict] = {}


def invalidate_health_cache():
    global _health_cache, _health_cache_ts
    _health_cache = None
    _health_cache_ts = 0


async def _probe_service(svc, client: httpx.AsyncClient, supervisor: Supervisor) -> ServiceHealthCheck:
    """Probe a single service's health endpoint."""
    info = supervisor.get_info(svc.id)
    is_running = info is not None and info.process.returncode is None

    if not is_running:
        return ServiceHealthCheck(
            id=svc.id,
            name=svc.name,
            status="stopped",
            healthy=None,
            latency_ms=None,
            error=None,
        )

    port = info.port
    for host in ("127.0.0.1", "localhost"):
        url = f"http://{host}:{port}/health"
        t0 = time.monotonic()
        try:
            resp = await client.get(url)
            elapsed = (time.monotonic() - t0) * 1000
            if resp.status_code < 500:
                return ServiceHealthCheck(
                    id=svc.id,
                    name=svc.name,
                    status="running",
                    healthy=True,
                    latency_ms=round(elapsed, 1),
                    error=None,
                )
            else:
                return ServiceHealthCheck(
                    id=svc.id,
                    name=svc.name,
                    status="running",
                    healthy=False,
                    latency_ms=round(elapsed, 1),
                    error=f"HTTP {resp.status_code}",
                )
        except httpx.ConnectError:
            continue
        except httpx.TimeoutException:
            return ServiceHealthCheck(
                id=svc.id,
                name=svc.name,
                status="running",
                healthy=False,
                latency_ms=None,
                error="timeout",
            )

    return ServiceHealthCheck(
        id=svc.id,
        name=svc.name,
        status="running",
        healthy=False,
        latency_ms=None,
        error="connection refused",
    )


@router.get("/system/health", response_model=SystemHealthResponse)
async def system_health(
    config: StackConfig = Depends(get_config),
    supervisor: Supervisor = Depends(get_supervisor),
):
    global _health_cache, _health_cache_ts

    now = time.monotonic()
    if _health_cache and (now - _health_cache_ts) < _HEALTH_CACHE_TTL:
        return _health_cache

    services = config.builtin_services
    async with httpx.AsyncClient(timeout=httpx.Timeout(3.0, connect=2.0)) as client:
        results = await asyncio.gather(
            *[_probe_service(svc, client, supervisor) for svc in services]
        )

    checks = list(results)
    running = [c for c in checks if c.status == "running"]
    healthy_count = sum(1 for c in running if c.healthy is True)
    stopped_count = sum(1 for c in checks if c.status == "stopped")

    if not running and stopped_count == len(checks):
        overall = "healthy"  # all stopped is a valid state, not unhealthy
    elif all(c.healthy is True for c in running):
        overall = "healthy"
    elif healthy_count > 0:
        overall = "degraded"
    else:
        overall = "unhealthy"

    response = SystemHealthResponse(
        status=overall,
        services=checks,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
    _health_cache = response
    _health_cache_ts = now
    return response


@router.get("/system/status", response_model=SystemStatus)
async def system_status(
    db: Database = Depends(get_db),
    arbiter: Arbiter = Depends(get_arbiter),
    supervisor: Supervisor = Depends(get_supervisor),
):
    models = await db.list_models()
    running = [m for m in models if m.status == ModelStatus.RUNNING]

    running_infos = []
    for m in running:
        uptime = supervisor.get_uptime(m.id)
        info = supervisor.get_info(m.id)
        running_infos.append(
            RunningModel(
                id=m.id,
                type=m.type.value,
                memory_used_gb=round(
                    info.memory_budget / (1024**3), 1
                ) if info else 0,
                endpoint=m.endpoint,
                uptime_seconds=uptime,
                requests_served=info.requests_served if info else 0,
            )
        )

    caps = Capabilities()
    for m in running:
        for cap in m.capabilities:
            match cap:
                case "chat" | "completion":
                    caps.chat_completion = True
                case "image_generation":
                    caps.image_generation = True
                case "speech_to_text":
                    caps.speech_to_text = True
                case "text_to_speech":
                    caps.text_to_speech = True
                case "voice_cloning":
                    caps.voice_cloning = True
                case "vision":
                    caps.vision = True

    return SystemStatus(
        memory=arbiter.get_memory_state(),
        running_models=running_infos,
        capabilities=caps,
        hardware=HardwareInfo(),
    )


@router.get("/models", response_model=list[ModelInfo])
async def list_models(
    db: Database = Depends(get_db),
    limit: int = 200,
    offset: int = 0,
):
    return await db.list_models(limit=limit, offset=offset)


@router.get("/models/{model_id}", response_model=ModelInfo)
async def get_model(
    model_id: str,
    db: Database = Depends(get_db),
):
    model = await db.get_model(model_id)
    if not model:
        raise HTTPException(404, f"Model '{model_id}' not found")
    return model


@router.post("/models/{model_id}/start")
async def start_model(
    model_id: str,
    db: Database = Depends(get_db),
    arbiter: Arbiter = Depends(get_arbiter),
    supervisor: Supervisor = Depends(get_supervisor),
    config: StackConfig = Depends(get_config),
):
    model = await db.get_model(model_id)
    if not model:
        raise HTTPException(404, f"Model '{model_id}' not found")
    if model.status == ModelStatus.RUNNING:
        # Check for stale state
        if supervisor.is_running(model_id):
            raise HTTPException(409, f"Model '{model_id}' is already running")
        # Stale DB state — clean up so we can proceed
        logger.warning("Model %s marked as running but no process found; fixing stale state", model_id)
        await arbiter.release(model_id)
        await db.update_status(model_id, ModelStatus.AVAILABLE)

    if not await arbiter.can_fit(model.estimated_vram):
        all_models = await db.list_models()
        result = arbiter.evaluate(model, all_models)
        raise HTTPException(
            409,
            detail={
                "message": (
                    f"Not enough memory. Need {result['required_memory_gb']:.1f} GB, "
                    f"have {result['available_memory_gb']:.1f} GB free."
                ),
                "conflicts": [c.model_dump() for c in result["conflicts"]],
                "alternatives": [a for a in result["alternatives"]],
            },
        )

    await arbiter.reserve(model_id, model.estimated_vram, model.priority)
    await db.update_status(model_id, ModelStatus.LOADING)

    await db.log_activity(
        "system",
        f"Model start requested: {model.name}",
        description=f"Estimated VRAM: {model.estimated_vram / (1024**3):.1f} GB",
        service_id=model_id,
        status="info",
        metadata={"model_id": model_id},
    )

    try:
        svc = _get_builtin_service_from_config(model_id, config)
        if svc:
            info = await supervisor.start_service(svc, model.estimated_vram)
        else:
            info = await supervisor.start_model(model, model.estimated_vram)
        endpoint = f"http://localhost:{info.port}"
        await db.update_status(model_id, ModelStatus.RUNNING, endpoint)
        invalidate_health_cache()
        updated = await db.get_model(model_id)
        return {"status": "started", "model": updated}
    except Exception as e:
        await arbiter.release(model_id)
        await db.update_status(model_id, ModelStatus.ERROR)
        invalidate_health_cache()
        raise HTTPException(500, f"Failed to start model: {e}")


@router.post("/models/{model_id}/stop")
async def stop_model(
    model_id: str,
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    arbiter: Arbiter = Depends(get_arbiter),
):
    model = await db.get_model(model_id)
    if not model:
        raise HTTPException(404, f"Model '{model_id}' not found")
    if model.status != ModelStatus.RUNNING:
        raise HTTPException(409, f"Model '{model_id}' is not running")

    await supervisor.stop_model(model_id)
    await arbiter.release(model_id)
    await db.update_status(model_id, ModelStatus.AVAILABLE)
    invalidate_health_cache()
    return {"status": "stopped", "model_id": model_id}


@router.post("/models/{model_id}/restart")
async def restart_model(
    model_id: str,
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    arbiter: Arbiter = Depends(get_arbiter),
    config: StackConfig = Depends(get_config),
):
    model = await db.get_model(model_id)
    if not model:
        raise HTTPException(404, f"Model '{model_id}' not found")

    if model.status == ModelStatus.RUNNING:
        await supervisor.stop_model(model_id)
        await arbiter.release(model_id)
        await db.update_status(model_id, ModelStatus.AVAILABLE)

    # Start the model with the same logic as start_model
    return await start_model(model_id, db, arbiter, supervisor, config)


@router.post("/evaluate", response_model=EvaluateResponse)
async def evaluate(
    request: EvaluateRequest,
    db: Database = Depends(get_db),
    arbiter: Arbiter = Depends(get_arbiter),
):
    model = await db.get_model(request.model_id)
    if not model:
        raise HTTPException(404, f"Model '{request.model_id}' not found")

    all_models = await db.list_models()
    result = arbiter.evaluate(model, all_models)

    return EvaluateResponse(
        feasible=result["feasible"],
        required_memory_gb=result["required_memory_gb"],
        available_memory_gb=result["available_memory_gb"],
        conflicts=result["conflicts"],
        alternatives=result["alternatives"],
    )


@router.post("/plan", response_model=PlanResponse)
async def create_plan(
    request: PlanRequest,
    db: Database = Depends(get_db),
    arbiter: Arbiter = Depends(get_arbiter),
):
    plan_id = str(uuid.uuid4())[:8]
    total_required = 0

    for action in request.actions:
        if action.get("action") == "start":
            model = await db.get_model(action["model_id"])
            if model:
                total_required += model.estimated_vram

    plan = {
        "plan_id": plan_id,
        "actions": request.actions,
        "feasible": total_required <= arbiter.free_for_models,
        "required_memory_gb": round(total_required / (1024**3), 1),
        "available_memory_gb": round(arbiter.free_for_models / (1024**3), 1),
    }
    _pending_plans[plan_id] = plan

    return PlanResponse(**plan)


@router.post("/execute")
async def execute_plan(
    request: ExecuteRequest,
    db: Database = Depends(get_db),
    arbiter: Arbiter = Depends(get_arbiter),
    supervisor: Supervisor = Depends(get_supervisor),
    config: StackConfig = Depends(get_config),
):
    plan = _pending_plans.pop(request.plan_id, None)
    if not plan:
        raise HTTPException(404, f"Plan '{request.plan_id}' not found")

    results = []
    for action in plan["actions"]:
        try:
            if action["action"] == "start":
                # Inline the start logic with dependencies
                result = await start_model(action["model_id"], db, arbiter, supervisor, config)
                results.append(
                    {"model_id": action["model_id"], "status": "started"}
                )
            elif action["action"] == "stop":
                # Inline the stop logic with dependencies
                result = await stop_model(action["model_id"], db, supervisor, arbiter)
                results.append(
                    {"model_id": action["model_id"], "status": "stopped"}
                )
        except HTTPException as e:
            results.append(
                {
                    "model_id": action["model_id"],
                    "status": "error",
                    "detail": str(e.detail),
                }
            )

    await db.log_activity(
        "system",
        "Plan executed",
        description=f"{len(plan['actions'])} actions, {sum(1 for r in results if r.get('status') == 'error')} errors",
        status="success" if all(r.get("status") != "error" for r in results) else "error",
        metadata={"plan_id": request.plan_id, "results": results},
    )

    return {"plan_id": request.plan_id, "results": results}


@router.get("/models/{model_id}/vllm-stats", response_model=VllmStats | None)
async def get_vllm_stats(
    model_id: str,
    db: Database = Depends(get_db),
):
    model = await db.get_model(model_id)
    if not model:
        raise HTTPException(404, f"Model '{model_id}' not found")
    if model.status != ModelStatus.RUNNING or model.backend.value != "vllm":
        return None
    from stack.server.api.vllm_metrics import fetch_vllm_stats
    return await fetch_vllm_stats()


@router.get("/models/{model_id}/request-log", response_model=list[RequestLogEntry])
async def get_request_log(
    model_id: str,
    db: Database = Depends(get_db),
):
    model = await db.get_model(model_id)
    if not model:
        raise HTTPException(404, f"Model '{model_id}' not found")
    if model.backend.value != "vllm":
        return []
    try:
        import httpx
        async with httpx.AsyncClient(timeout=5.0) as http:
            resp = await http.get("http://127.0.0.1:8000/requests")
            resp.raise_for_status()
            return resp.json()
    except (httpx.ConnectError, httpx.TimeoutException):
        return []


@router.post("/registry/scan")
async def trigger_scan(
    registry: Registry = Depends(get_registry),
):
    discovered = await registry.scan_all()
    return {"scanned": len(discovered), "models": [m.id for m in discovered]}


@router.get("/system/activities", response_model=list[ActivityEntry])
async def get_activities(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    type: str | None = Query(default=None),
    db: Database = Depends(get_db),
):
    activities = await db.get_activities(limit=limit, offset=offset, activity_type=type)
    return [ActivityEntry(**a) for a in activities]


# --- Config Management ---

_CONFIG_PATH = "config.yaml"


@router.get("/system/config", response_model=ConfigResponse)
async def get_config_endpoint(
    config: StackConfig = Depends(get_config),
):
    """Return the current configuration with secrets masked."""
    return config_to_dict(config, mask_secrets=True)


@router.patch("/system/config")
async def update_config(
    data: ConfigUpdateRequest,
    config: StackConfig = Depends(get_config),
    db: Database = Depends(get_db),
):
    """Update safe configuration fields and persist to disk atomically."""
    if data.memory is not None:
        config.memory.system_reserved_gb = data.memory.system_reserved_gb
        config.memory.stack_overhead_gb = data.memory.stack_overhead_gb
        config.memory.scan_interval_s = data.memory.scan_interval_s

    if data.registry is not None:
        # Validate watched_paths to prevent path traversal attacks
        validated_paths = []
        from pathlib import Path as _P
        default_models_root = _P.home() / "models"

        for path_str in data.registry.watched_paths:
            try:
                path = _P(path_str)
                # Resolve to normalize any .. components
                resolved = path.resolve()

                # Check for explicit path traversal in original string
                if ".." in path.as_posix().split("/"):
                    raise ValueError(f"Path traversal detected: '{path_str}' contains '..'")

                # Ensure path is within allowed directory (user's models folder or system)
                # Allow both user's models directory and absolute paths that don't traverse
                if resolved.exists():
                    # If it's under the default models root, ensure it stays there
                    if str(resolved).startswith(str(default_models_root)):
                        # Resolve canonical path to detect symlink bypass attempts
                        try:
                            canonical = resolved.resolve(strict=True)
                            # Verify both the resolved path AND its canonical form stay within bounds
                            if not resolved.is_relative_to(default_models_root):
                                raise ValueError(f"Path '{resolved}' escapes models root")
                            if not canonical.is_relative_to(default_models_root):
                                raise ValueError(f"Path '{resolved}' escapes models root via symlink")
                        except (OSError, ValueError) as e:
                            raise ValueError(f"Path validation failed for '{resolved}': {e}")

                validated_paths.append(str(resolved))
                logger.debug(f"Validated registry path: {resolved}")
            except (OSError, ValueError) as e:
                logger.warning(f"Invalid registry path '{path_str}': {e}")
                raise HTTPException(
                    400,
                    detail=f"Invalid watched path '{path_str}': {e}"
                )

        config.registry.watched_paths = validated_paths
        config.registry.scan_interval_s = data.registry.scan_interval_s

    if data.builtin_services is not None:
        from stack.config import BuiltinService
        config.builtin_services = [BuiltinService(**s.model_dump()) for s in data.builtin_services]

    save_config(config, _CONFIG_PATH)

    await db.log_activity(
        "system",
        "Configuration updated",
        description="Settings saved via the Settings UI",
        status="info",
        metadata={"fields": [k for k, v in data.model_dump().items() if v is not None]},
    )

    return {"status": "ok", "config": config_to_dict(config, mask_secrets=True)}


@router.post("/system/config/reload")
async def reload_config(
    config: StackConfig = Depends(get_config),
    db: Database = Depends(get_db),
):
    """Reload configuration from disk, replacing the in-memory config."""
    new_cfg = load_config(_CONFIG_PATH)
    # Copy mutable fields into the existing config object so all modules
    # holding a reference to config see the updates.
    config.server = new_cfg.server
    config.memory = new_cfg.memory
    config.registry = new_cfg.registry
    config.model_defaults = new_cfg.model_defaults
    config.model_overrides = new_cfg.model_overrides
    config.builtin_services = new_cfg.builtin_services
    config.api_keys = new_cfg.api_keys

    await db.log_activity(
        "system",
        "Configuration reloaded from disk",
        description="Full reload triggered via the Settings UI",
        status="info",
    )

    return {"status": "ok", "config": config_to_dict(config, mask_secrets=True)}


@router.get("/docs")
async def api_docs():
    return _API_DOCS


@router.get("/docs/html")
async def api_docs_html():
    sections = _API_DOCS["sections"]
    rows = []
    for sec in sections:
        auth_badge = ' <span style="background:#f59e0b;color:#000;padding:1px 6px;border-radius:3px;font-size:10px;font-weight:600">AUTH REQUIRED</span>' if sec.get("auth_required") else ""
        rows.append(f'<h2 style="color:#a78bfa;border-bottom:1px solid #333;padding-bottom:4px;margin-top:24px">{sec["name"]}{auth_badge}</h2>')
        rows.append('<table style="width:100%;border-collapse:collapse;font-size:13px">')
        rows.append('<tr style="background:#1e1e2e"><th style="text-align:left;padding:6px 8px;color:#9ca3af">Method</th><th style="text-align:left;padding:6px 8px;color:#9ca3af">Path</th><th style="text-align:left;padding:6px 8px;color:#9ca3af">Description</th></tr>')
        for ep in sec["endpoints"]:
            method_color = {"GET": "#34d399", "POST": "#60a5fa", "PATCH": "#fbbf24", "DELETE": "#f87171", "WS": "#22d3ee"}.get(ep["method"], "#9ca3af")
            rows.append(f'<tr style="border-bottom:1px solid #1e1e2e"><td style="padding:6px 8px"><span style="color:{method_color};font-weight:600">{ep["method"]}</span></td><td style="padding:6px 8px;font-family:monospace;color:#e5e7eb">{ep["path"]}</td><td style="padding:6px 8px;color:#d1d5db">{ep["description"]}</td></tr>')
        rows.append('</table>')

    html = f"""<!DOCTYPE html>
<html><head><title>Stack Voice API Docs</title>
<style>body{{font-family:-apple-system,sans-serif;background:#0f0f17;color:#e5e7eb;max-width:960px;margin:0 auto;padding:24px}}
h1{{color:#818cf8}}code{{background:#1e1e2e;padding:2px 6px;border-radius:3px;font-size:12px}}
a{{color:#818cf8}}</style></head><body>
<h1>Stack Voice API</h1>
<p>Base URL: <code>{_API_DOCS['baseUrl']}</code></p>
<p>Auth: <code>Authorization: Bearer &lt;api_key&gt;</code> (required for External API endpoints)</p>
{''.join(rows)}
<p style="margin-top:32px;color:#6b7280;font-size:11px">Generated by Stack Voice API v{_API_DOCS['version']}</p>
</body></html>"""
    return HTMLResponse(content=html)


_API_DOCS = {
    "name": "Stack Voice API",
    "version": "1.0.0",
    "baseUrl": "/api/v1",
    "auth": {
        "type": "Bearer Token",
        "description": "External endpoints require an API key passed via Authorization header",
        "header": "Authorization: Bearer <api_key>",
        "protected_prefix": "/api/v1/voice/external",
    },
    "sections": [
        {
            "name": "System",
            "endpoints": [
                {"method": "GET", "path": "/system/status", "description": "Get system status including memory, running models, and capabilities", "response": "SystemStatus"},
                {"method": "GET", "path": "/system/health", "description": "Get service health rollup with per-service probe results (cached 10s)", "response": "SystemHealthResponse"},
                {"method": "GET", "path": "/models", "description": "List all registered models", "response": "ModelInfo[]"},
                {"method": "GET", "path": "/models/{model_id}", "description": "Get details for a specific model", "response": "ModelInfo"},
                {"method": "POST", "path": "/models/{model_id}/start", "description": "Start a model (loads into memory)", "response": "{status, model}"},
                {"method": "POST", "path": "/models/{model_id}/stop", "description": "Stop a running model", "response": "{status, model_id}"},
                {"method": "POST", "path": "/models/{model_id}/restart", "description": "Restart a model", "response": "{status, model}"},
                {"method": "POST", "path": "/registry/scan", "description": "Trigger model discovery scan", "response": "{scanned, models}"},
            ],
        },
        {
            "name": "Voice - STT (Speech-to-Text)",
            "endpoints": [
                {
                    "method": "POST", "path": "/voice/transcribe",
                    "description": "Transcribe audio using Whisper STT",
                    "content_type": "multipart/form-data",
                    "params": [
                        {"name": "file", "type": "file", "required": True, "description": "Audio file (wav, mp3, webm, etc.)"},
                        {"name": "language", "type": "string", "required": False, "description": "Language hint (e.g. 'en', 'es')"},
                    ],
                    "response": '{"text": "...", "language": "en", "duration": 5.2}',
                },
            ],
        },
        {
            "name": "Voice - TTS (Text-to-Speech)",
            "endpoints": [
                {
                    "method": "POST", "path": "/voice/synthesize",
                    "description": "Synthesize speech. Saves to generation history automatically. Applies pronunciation dictionary.",
                    "content_type": "multipart/form-data",
                    "params": [
                        {"name": "text", "type": "string", "required": True, "description": "Text to synthesize"},
                        {"name": "ref_text", "type": "string", "required": False, "default": "", "description": "Reference text matching the voice sample"},
                        {"name": "preset_id", "type": "string", "required": False, "default": "", "description": "Voice preset ID (resolves ref audio automatically)"},
                        {"name": "ref_audio", "type": "file", "required": False, "description": "Custom reference audio for voice cloning"},
                        {"name": "speed", "type": "float", "required": False, "default": 1.0, "description": "Speech speed (0.5-2.0)"},
                        {"name": "cfg_strength", "type": "float", "required": False, "default": 2.0, "description": "How closely to match the reference voice (0.5-5.0)"},
                        {"name": "nfe_step", "type": "int", "required": False, "default": 32, "description": "Quality steps (8-64). Higher = better but slower"},
                        {"name": "sway_sampling_coef", "type": "float", "required": False, "default": -1.0, "description": "Variation (-1.0 consistent to 1.0 random)"},
                        {"name": "remove_silence", "type": "bool", "required": False, "default": False, "description": "Remove silence from output"},
                        {"name": "seed", "type": "string", "required": False, "default": "", "description": "Random seed for reproducibility"},
                        {"name": "cross_fade_duration", "type": "float", "required": False, "default": 0.15, "description": "Cross-fade duration for long text chunks (seconds)"},
                    ],
                    "response": "audio/wav binary. Header: X-Generation-Id",
                },
                {
                    "method": "POST", "path": "/voice/synthesize/stream",
                    "description": "Stream synthesized audio in chunks for real-time playback",
                    "content_type": "multipart/form-data",
                    "params": "Same as /voice/synthesize",
                    "response": "Streaming audio/wav chunks (8KB each)",
                },
                {
                    "method": "POST", "path": "/voice/synthesize/markup",
                    "description": "Synthesize with SSML-like markup tags. Supported: [slow]...[/slow] [fast]...[/fast] [whisper]...[/whisper] [break] [pause:Xs]",
                    "content_type": "application/json",
                    "params": [
                        {"name": "text", "type": "string", "required": True, "description": "Text with markup tags"},
                        {"name": "preset_id", "type": "string", "required": False, "description": "Voice preset ID"},
                        {"name": "nfe_step", "type": "int", "required": False, "default": 32},
                        {"name": "remove_silence", "type": "bool", "required": False, "default": False},
                    ],
                    "response": "audio/wav binary",
                },
            ],
        },
        {
            "name": "Voice - Presets",
            "endpoints": [
                {"method": "GET", "path": "/voice/presets", "description": "List voice presets. Optional filters: ?q=search&emotion=warm&tag=spanish", "params": [{"name": "q", "type": "string", "required": False, "description": "Search name/description"}, {"name": "emotion", "type": "string", "required": False, "description": "Filter by emotion (warm, intense, soft, etc.)"}, {"name": "tag", "type": "string", "required": False, "description": "Filter by tag (spanish, dramatic, etc.)"}], "response": "VoicePreset[]"},
                {"method": "GET", "path": "/voice/presets/{preset_id}/audio", "description": "Get preset reference audio file", "response": "audio/wav"},
                {"method": "POST", "path": "/voice/presets", "description": "Create a new voice preset", "content_type": "multipart/form-data", "params": [{"name": "name", "type": "string", "required": True}, {"name": "audio", "type": "file", "required": True}, {"name": "ref_text", "type": "string"}, {"name": "description", "type": "string"}, {"name": "gender", "type": "string"}, {"name": "accent", "type": "string"}]},
                {"method": "PATCH", "path": "/voice/presets/{preset_id}", "description": "Update a voice preset (name, description, audio, etc.)", "content_type": "multipart/form-data"},
                {"method": "DELETE", "path": "/voice/presets/{preset_id}", "description": "Delete a voice preset and its audio file"},
            ],
        },
        {
            "name": "Voice - Generation History",
            "endpoints": [
                {"method": "GET", "path": "/voice/history", "description": "List generation history", "params": [{"name": "starred", "type": "bool", "required": False, "description": "Filter to starred only"}], "response": "GenerationRecord[]"},
                {"method": "GET", "path": "/voice/history/{gen_id}/audio", "description": "Get audio for a generation", "response": "audio/wav"},
                {"method": "PATCH", "path": "/voice/history/{gen_id}", "description": "Update generation (star, tags)", "content_type": "application/json", "params": [{"name": "starred", "type": "bool"}, {"name": "tags", "type": "string[]"}]},
                {"method": "DELETE", "path": "/voice/history/{gen_id}", "description": "Delete a generation and its audio"},
                {"method": "POST", "path": "/voice/history/{gen_id}/regenerate", "description": "Re-generate from saved parameters"},
            ],
        },
        {
            "name": "Voice - Pronunciation Dictionary",
            "endpoints": [
                {"method": "GET", "path": "/voice/pronunciations", "description": "List all pronunciation entries", "response": "PronunciationEntry[]"},
                {"method": "POST", "path": "/voice/pronunciations", "description": "Add pronunciation rule (auto-applied during synthesis)", "content_type": "multipart/form-data", "params": [{"name": "word", "type": "string", "required": True}, {"name": "replacement", "type": "string", "required": True}, {"name": "description", "type": "string"}]},
                {"method": "PATCH", "path": "/voice/pronunciations/{entry_id}", "description": "Update a pronunciation entry"},
                {"method": "DELETE", "path": "/voice/pronunciations/{entry_id}", "description": "Delete a pronunciation entry"},
            ],
        },
        {
            "name": "Voice - Batch Generation",
            "endpoints": [
                {"method": "POST", "path": "/voice/batch", "description": "Start batch generation job", "content_type": "application/json", "params": [{"name": "texts", "type": "string[]", "required": True}, {"name": "preset_id", "type": "string"}, {"name": "speed", "type": "float", "default": 1.0}, {"name": "cfg_strength", "type": "float", "default": 2.0}, {"name": "nfe_step", "type": "int", "default": 32}], "response": '{"job_id": "...", "total": 5}'},
                {"method": "GET", "path": "/voice/batch/{job_id}", "description": "Get batch job status", "response": '{"id", "status", "total", "completed", "error"}'},
                {"method": "GET", "path": "/voice/batch/{job_id}/download", "description": "Download completed batch as ZIP of numbered WAVs", "response": "application/zip"},
            ],
        },
        {
            "name": "Voice - Dialogue",
            "endpoints": [
                {"method": "POST", "path": "/voice/dialogue/preview", "description": "Parse dialogue script and return speakers/lines without generating", "content_type": "application/json", "params": [{"name": "script", "type": "string", "required": True, "description": "Format: [Speaker]: Their line"}, {"name": "speaker_presets", "type": "object", "description": "Map of speaker name to preset ID"}], "response": '{"speakers": [...], "line_count": N, "lines": [...]}'},
                {"method": "POST", "path": "/voice/dialogue", "description": "Generate multi-speaker dialogue audio", "content_type": "application/json", "params": "Same as preview + synthesis params", "response": "audio/wav binary"},
            ],
        },
        {
            "name": "Voice - A/B Compare",
            "endpoints": [
                {"method": "POST", "path": "/voice/compare/{preset_id}", "description": "Generate audio with a specific preset for A/B comparison", "content_type": "multipart/form-data", "params": [{"name": "text", "type": "string", "required": True}, {"name": "speed", "type": "float"}, {"name": "cfg_strength", "type": "float"}, {"name": "nfe_step", "type": "int"}], "response": "audio/wav binary"},
            ],
        },
        {
            "name": "Voice - Ambient Mixer",
            "endpoints": [
                {"method": "GET", "path": "/voice/ambient", "description": "List ambient background tracks", "response": "AmbientTrack[]"},
                {"method": "POST", "path": "/voice/ambient", "description": "Upload an ambient background track", "content_type": "multipart/form-data", "params": [{"name": "name", "type": "string", "required": True}, {"name": "audio", "type": "file", "required": True}, {"name": "category", "type": "string"}]},
                {"method": "DELETE", "path": "/voice/ambient/{track_id}", "description": "Delete an ambient track"},
                {"method": "POST", "path": "/voice/mix", "description": "Mix voice audio with ambient background. Supports ducking.", "content_type": "multipart/form-data", "params": [{"name": "voice_audio", "type": "file", "required": True}, {"name": "ambient_track_id", "type": "string", "required": True}, {"name": "bg_volume", "type": "float", "default": 0.3}, {"name": "ducking", "type": "bool", "default": True}], "response": "audio/wav binary"},
            ],
        },
        {
            "name": "WebSocket - Streaming TTS",
            "endpoints": [
                {
                    "method": "WS", "path": "/ws/tts",
                    "description": "WebSocket for real-time TTS streaming. Send JSON commands, receive binary audio chunks.",
                    "send": '{"text": "...", "preset_id": "...", "speed": 1.0, "cfg_strength": 2.0, "nfe_step": 32, "sway_sampling_coef": -1.0, "remove_silence": false, "seed": "", "cross_fade_duration": 0.15}',
                    "receive": "Binary WAV chunks followed by JSON: {type: 'done', duration: N, bytes: N} or {type: 'error', message: '...'}",
                },
            ],
        },
        {
            "name": "External API (requires API key)",
            "auth_required": True,
            "endpoints": [
                {"method": "GET", "path": "/voice/external/health", "description": "Check STT/TTS service availability", "response": '{"stt": "running|down", "tts": "running|down"}'},
                {"method": "GET", "path": "/voice/external/presets", "description": "List presets for external consumers", "response": "[{id, name, description, gender, accent}]"},
                {"method": "POST", "path": "/voice/external/synthesize", "description": "Synthesize speech from JSON. Preset audio resolved server-side.", "content_type": "application/json", "params": [{"name": "text", "type": "string", "required": True}, {"name": "preset_id", "type": "string"}, {"name": "speed", "type": "float", "default": 1.0}, {"name": "cfg_strength", "type": "float", "default": 2.0}, {"name": "nfe_step", "type": "int", "default": 32}], "response": "audio/wav binary"},
                {"method": "POST", "path": "/voice/external/transcribe", "description": "Transcribe audio (binary body)", "content_type": "audio/wav", "response": '{"text": "..."}'},
            ],
        },
    ],
}
