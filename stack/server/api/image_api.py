"""External image generation API with API key authentication.

Provides external access to image generation with key-based auth.
Follows the same patterns as music_api.py.
"""

import asyncio
import logging
import uuid
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from stack.config import StackConfig
from stack.core.arbiter import Arbiter
from stack.core.autostart import ensure_service_running
from stack.core.image_cache import image_cache
from stack.core.lora import scan_loras
from stack.core.media_serving import serve_image_with_format
from stack.core.paths import GENERATIONS_DIR, assert_within
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.models import ImageConfig
from stack.server.api.auth import require_api_key
from stack.server.api.image import (
    _find_lora_dir,
    _run_generation,
)
from stack.server.api.services import _get_service_endpoint
from stack.server.dependencies import get_arbiter, get_config, get_db, get_supervisor

logger = logging.getLogger("stack.image_api")

router = APIRouter(prefix="/api/v1/image/external", dependencies=[Depends(require_api_key)])

_SERVICE_ID = "ernie-image"


def init_image_api(*args, **kwargs):  # back-compat no-op; deps come via Depends()
    pass



# --- Request Models ---


class ExternalGenerateRequest(BaseModel):
    """Request body for external image generation."""

    config: ImageConfig = Field(
        default_factory=ImageConfig,
        description="Image generation configuration",
    )


class ExternalBatchRequest(BaseModel):
    """Request body for batch image generation."""

    generations: list[ImageConfig] = Field(
        ...,
        min_length=1,
        max_length=10,
        description="List of image configurations (max 10)",
    )


# --- Endpoints ---


@router.get("/health")
async def health_check():
    """Check health of the image generation service."""
    endpoint = _get_service_endpoint(_SERVICE_ID)
    if not endpoint:
        return {"status": "unavailable", "service": _SERVICE_ID, "message": "Service not running"}

    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(f"{endpoint}/health")
            if resp.status_code == 200:
                return resp.json()
    except Exception as e:
        logger.error("Health check failed: %s", e)

    return {"status": "error", "service": _SERVICE_ID}


@router.get("/loras")
async def list_loras():
    """List available LoRA adapters."""
    return scan_loras(_find_lora_dir())


@router.post("/generate")
async def external_generate(
    req: ExternalGenerateRequest,
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    stack_config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    """Generate images with the given configuration."""
    # Auto-start the image service if needed
    success, _was_running, err = await ensure_service_running(
        _SERVICE_ID, supervisor, db, stack_config, arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint(_SERVICE_ID)
    if not endpoint:
        raise HTTPException(503, f"{_SERVICE_ID} service is not running")

    # Check cache first for seeded generations
    if req.config.seed is not None:
        cached = image_cache.get(
            prompt=req.config.prompt,
            negative_prompt=req.config.negative_prompt,
            width=req.config.width,
            height=req.config.height,
            num_inference_steps=req.config.num_inference_steps,
            guidance_scale=req.config.guidance_scale,
            seed=req.config.seed,
            lora_name=req.config.lora_name,
            lora_strength=req.config.lora_strength,
        )
        if cached:
            cached_gen, cached_path = cached
            if Path(cached_path).exists():
                gen = await db.get_image_generation(cached_gen)
                if gen:
                    return {"id": cached_gen, "status": "completed", "cached": True}

    # Create generation in database
    generation = await db.save_image_generation(req.config)

    # Start generation in background
    gen_dir = GENERATIONS_DIR
    gen_dir.mkdir(exist_ok=True)

    task = asyncio.create_task(
        _run_generation(generation.id, req.config, gen_dir, endpoint)
    )

    return {
        "id": generation.id,
        "status": "started",
        "config": req.config.model_dump(),
    }


@router.get("/generate/{gen_id}")
async def get_generation(gen_id: str, db: Database = Depends(get_db)):
    """Get status of a generation."""
    gen = await db.get_image_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    return gen


@router.get("/generate/{gen_id}/image/{index}")
async def get_generation_image(
    gen_id: str,
    index: int,
    format: str = Query(default="", description="Output format: png, jpeg, webp"),
    db: Database = Depends(get_db),
):
    """Get image from a generation with format conversion."""
    gen = await db.get_image_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    if not gen.image_paths or index < 0 or index >= len(gen.image_paths):
        raise HTTPException(404, "Image not found")

    try:
        path = assert_within(GENERATIONS_DIR, Path(gen.image_paths[index]))
    except ValueError:
        raise HTTPException(404, "Image file not found")
    if not path.exists():
        raise HTTPException(404, "Image file not found")

    return serve_image_with_format(path, format, fallback_on_error=False)


@router.post("/generate/batch")
async def external_generate_batch(
    req: ExternalBatchRequest,
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    stack_config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    """Generate multiple images in batch."""
    if not req.generations:
        raise HTTPException(400, "Empty batch request")

    if len(req.generations) > 10:
        raise HTTPException(400, "Maximum batch size is 10")

    # Auto-start the image service if needed
    success, _was_running, err = await ensure_service_running(
        _SERVICE_ID, supervisor, db, stack_config, arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint(_SERVICE_ID)
    if not endpoint:
        raise HTTPException(503, f"{_SERVICE_ID} service is not running")

    results = []
    gen_dir = GENERATIONS_DIR
    gen_dir.mkdir(exist_ok=True)

    for config in req.generations:
        generation = await db.save_image_generation(config)
        results.append({"id": generation.id, "status": "started"})

        task = asyncio.create_task(
            _run_generation(generation.id, config, gen_dir, endpoint)
        )

    return {
        "batch_id": str(uuid.uuid4())[:8],
        "generations": results,
    }


@router.get("/history")
async def list_history(
    starred: bool | None = Query(None, description="Filter by starred status"),
    search: str | None = Query(None, description="Search in prompt"),
    width: int | None = Query(None, description="Filter by width"),
    height: int | None = Query(None, description="Filter by height"),
    date_from: str | None = Query(None, description="ISO date start (YYYY-MM-DD)"),
    date_to: str | None = Query(None, description="ISO date end (YYYY-MM-DD)"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Database = Depends(get_db),
):
    """List image generations with SQL-level search and filter support."""
    return await db.list_image_generations(
        starred_only=bool(starred),
        limit=limit,
        offset=offset,
        search=search,
        width=width,
        height=height,
        date_from=date_from,
        date_to=date_to,
    )
