# stack/server/api/services.py
from __future__ import annotations

import httpx
from fastapi import APIRouter, HTTPException, Depends

from stack.config import BuiltinService, StackConfig
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.models import Backend, ModelInfo, ModelStatus, ModelType
from stack.server.dependencies import (
    get_supervisor,
    get_config,
    get_db,
)

router = APIRouter()


def _get_builtin_service(service_id: str, config: StackConfig) -> BuiltinService | None:
    return next(
        (s for s in config.builtin_services if s.id == service_id), None
    )


def _get_service_endpoint(service_id: str, supervisor: Supervisor | None = None) -> str | None:
    if supervisor is None:
        # Legacy callers (voice/music/image routers) call this with only the
        # service id; fall back to the app-wide supervisor instance.
        from stack.main import app
        supervisor = getattr(app.state, "supervisor", None)
    if supervisor is None:
        return None
    info = supervisor.get_info(service_id)
    if info and info.process.returncode is None:
        return f"http://localhost:{info.port}"
    return None


async def _register_services(config: StackConfig, db: Database):
    for svc in config.builtin_services:
        existing = await db.get_model(svc.id)
        if existing and existing.status in (ModelStatus.RUNNING, ModelStatus.LOADING):
            continue
        model_type = ModelType(svc.type) if svc.type in [e.value for e in ModelType] else ModelType.VOICE
        meta = _builtin_metadata(svc)

        model = ModelInfo(
            id=svc.id,
            name=svc.name,
            type=model_type,
            path=f"builtin:{svc.runner}",
            backend=Backend(svc.backend),
            size_disk=meta["size_disk"],
            estimated_vram=int(svc.estimated_vram_gb * (1024**3)),
            quantization=meta["quantization"],
            parameters=meta["parameters"],
            priority=svc.priority,
            capabilities=svc.capabilities,
            status=ModelStatus.AVAILABLE,
        )
        await db.upsert_model(model)


def _builtin_metadata(svc: BuiltinService) -> dict:
    """Return size_disk, quantization, and parameters for a builtin service."""
    # Preserve previously scanned values if available
    if svc.id == "whisper-stt":
        return {"size_disk": 3_100_000_000, "quantization": "INT8", "parameters": "1.5B"}
    if svc.id == "f5-tts":
        return {"size_disk": 1_300_000_000, "quantization": "FP16", "parameters": "1.2B"}
    if svc.id == "ace-step":
        return {"size_disk": 21_000_000_000, "quantization": "FP16", "parameters": "Turbo"}
    if svc.id == "qwen-122b":
        return {"size_disk": 70_000_000_000, "quantization": "INT4", "parameters": "122B"}
    return {"size_disk": 0, "quantization": "", "parameters": ""}


@router.get("/services", response_model=list[ModelInfo])
async def list_services(
    config: StackConfig = Depends(get_config),
    db: Database = Depends(get_db),
):
    svc_ids = {s.id for s in config.builtin_services}
    all_models = await db.list_models()
    return [m for m in all_models if m.id in svc_ids]


@router.get("/services/{service_id}/health")
async def service_health(
    service_id: str,
    supervisor: Supervisor = Depends(get_supervisor),
):
    endpoint = _get_service_endpoint(service_id, supervisor)
    if not endpoint:
        raise HTTPException(409, f"Service '{service_id}' is not running")
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(f"{endpoint}/health")
            return resp.json()
    except httpx.ConnectError:
        raise HTTPException(503, f"Service '{service_id}' runner unreachable")
    except httpx.TimeoutException:
        raise HTTPException(504, f"Service '{service_id}' health check timed out")
