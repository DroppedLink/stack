"""External image generation API with API key authentication.

Provides external access to image generation with key-based auth.
Follows the same patterns as music_api.py.
"""

import asyncio
import io
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, FileResponse
from PIL import Image
from pydantic import BaseModel, Field

from stack.config import StackConfig
from stack.core.arbiter import Arbiter
from stack.core.autostart import ensure_service_running
from stack.core.image_cache import image_cache
from stack.core.paths import GENERATIONS_DIR, assert_within
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.models import ImageConfig, ImageGeneration, LoRAModel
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
    lora_dir = _find_lora_dir()
    if not lora_dir:
        return []

    results = []
    for d in sorted(lora_dir.iterdir()):
        if not d.is_dir():
            continue
        has_config = (d / "adapter_config.json").exists()
        has_weights = (d / "adapter_model.safetensors").exists() or (d / "pytorch_lora_weights.safetensors").exists()
        if not has_config or not has_weights:
            continue

        weights_path = d / "adapter_model.safetensors" if (d / "adapter_model.safetensors").exists() else d / "pytorch_lora_weights.safetensors"
        meta = {}
        meta_path = d / "meta.json"
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text())
            except json.JSONDecodeError:
                pass
        model_size = weights_path.stat().st_size / (1024 * 1024)
        results.append({
            "name": d.name,
            "display_name": meta.get("display_name", d.name),
            "trigger_words": meta.get("trigger_words", ""),
            "strength": meta.get("recommended_strength", 1.0),
            "size_mb": round(model_size, 1),
            "description": meta.get("description", ""),
        })

    return results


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

    format_map = {
        "png": "image/png",
        "jpeg": "image/jpeg",
        "jpg": "image/jpeg",
        "webp": "image/webp",
    }

    # If no format conversion requested, serve the original file
    if not format or format.lower() not in format_map:
        ext = path.suffix.lower().lstrip(".")
        media_type = format_map.get(ext, "image/png")
        return FileResponse(
            str(path),
            media_type=media_type,
            filename=path.name,
            content_disposition_type="inline",
        )

    output_format = format.lower()
    if output_format not in format_map:
        raise HTTPException(422, f"Unsupported format '{format}'. Use: png, jpeg, webp")

    # If requested format matches source, serve directly
    source_ext = path.suffix.lower().lstrip(".")
    if output_format in (source_ext,) or (output_format == "jpg" and source_ext == "jpeg"):
        media_type = format_map.get(source_ext, "image/png")
        return FileResponse(
            str(path),
            media_type=media_type,
            filename=path.name,
            content_disposition_type="inline",
        )

    # Convert to requested format using Pillow
    try:
        img = Image.open(str(path))
        buf = io.BytesIO()
        if output_format in ("jpeg", "jpg") and img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.save(buf, format=output_format.upper() if output_format != "jpg" else "JPEG")
        return Response(
            content=buf.getvalue(),
            media_type=format_map[output_format],
            headers={
                "Content-Disposition": f"inline; filename=\"{path.stem}.{output_format}\"",
            },
        )
    except Exception as e:
        logger.error("Image format conversion failed for %s: %s", gen_id, e)
        raise HTTPException(500, f"Image conversion failed: {e}")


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
