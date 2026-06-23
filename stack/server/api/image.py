"""Internal image generation API.

Provides endpoints for image generation, history management, LoRA discovery,
and presets. Follows the same patterns as music.py.
"""

import asyncio
import io
import json
import logging
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import FileResponse
from PIL import Image

from stack.config import StackConfig
from stack.core.arbiter import Arbiter
from stack.core.autostart import ensure_service_running
from stack.core.image_cache import image_cache
from stack.core.paths import GENERATIONS_DIR, assert_within
from stack.core.prompt_enhancer import enhance_image_prompt
from stack.core.request_context import request_id
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.models import (
    ImageConfig,
    ImageGenerateRequest,
    ImageGeneration,
    ImageHistoryUpdateRequest,
    ImagePresetCreateRequest,
    ImagePresetUpdateRequest,
    LoRAModel,
)
from stack.server.api.services import _get_service_endpoint
from stack.server.dependencies import (
    _get_arbiter,
    _get_config,
    _get_db,
    _get_supervisor,
    get_arbiter,
    get_config,
    get_db,
    get_supervisor,
)

logger = logging.getLogger("stack.image")

router = APIRouter()

_running_generations: set[asyncio.Task] = set()
_MAX_CONCURRENT_GENERATIONS = 2
_generation_lock = asyncio.Lock()

# Thumbnail cache directory
_THUMBNAIL_DIR = GENERATIONS_DIR / "thumbnails"
_THUMBNAIL_DIR.mkdir(parents=True, exist_ok=True)

_SERVICE_ID = "ernie-image"


def init_image(*args, **kwargs):  # back-compat no-op; deps come via Depends()/app.state
    pass


def _schedule_generation_task(gen_id: str, config: ImageConfig, delay: float):
    """Create a background task that waits `delay` seconds then runs a generation."""

    async def _run_scheduled():
        db = _get_db()
        if db is None:
            return
        try:
            await asyncio.sleep(delay)
            # Check if still scheduled (not cancelled)
            gen = await db.get_image_generation(gen_id)
            if gen and gen.status == "scheduled":
                # Auto-start the image service if needed
                success, _, err = await ensure_service_running(
                    _SERVICE_ID, _get_supervisor(), db, _get_config(), _get_arbiter(),
                )
                if not success:
                    logger.error("Failed to start %s for scheduled generation: %s", _SERVICE_ID, err)
                    await db.update_image_generation_status(gen_id, "failed", scheduled_for=None)
                    return

                endpoint = _get_service_endpoint(_SERVICE_ID)
                if not endpoint:
                    logger.error("%s service not available for scheduled generation", _SERVICE_ID)
                    await db.update_image_generation_status(gen_id, "failed", scheduled_for=None)
                    return

                gen_dir = GENERATIONS_DIR
                req_id = request_id.get()
                await _run_generation(gen_id, config, gen_dir, endpoint, req_id)
        except Exception as e:
            logger.error("Scheduled generation failed for %s: %s", gen_id, e)
            await db.update_image_generation_status(gen_id, "failed", scheduled_for=None)

    task = asyncio.create_task(_run_scheduled())

    def _on_task_done(t: asyncio.Task):
        _running_generations.discard(t)
        if not t.cancelled() and (exc := t.exception()):
            logger.error("Scheduled generation task failed: %s", exc)

    _running_generations.add(task)
    task.add_done_callback(_on_task_done)


async def _start_scheduled_checker():
    """On startup, recover any scheduled generations that survived a restart.

    Queries the DB for generations with status='scheduled'. For each one:
    - If scheduled_for is in the past, execute immediately.
    - If in the future, re-schedule with asyncio.sleep.
    """
    db = _get_db()
    if db is None:
        return
    try:
        scheduled = await db.get_scheduled_image_generations()
        if not scheduled:
            return

        now = datetime.now(timezone.utc)
        logger.info("Found %d scheduled image generation(s) to recover", len(scheduled))

        for gen in scheduled:
            if not gen.scheduled_for:
                logger.warning(
                    "Scheduled generation %s has no scheduled_for time; executing immediately",
                    gen.id,
                )
                delay = 0
            else:
                try:
                    scheduled_time = datetime.fromisoformat(gen.scheduled_for)
                except ValueError:
                    logger.error(
                        "Invalid scheduled_for '%s' for generation %s; executing immediately",
                        gen.scheduled_for, gen.id,
                    )
                    delay = 0
                else:
                    remaining = (scheduled_time - now).total_seconds()
                    if remaining <= 0:
                        logger.info(
                            "Scheduled generation %s is overdue (%.0fs); executing immediately",
                            gen.id, -remaining,
                        )
                        delay = 0
                    else:
                        delay = remaining
                        logger.info(
                            "Re-scheduling generation %s in %.0fs (scheduled_for=%s)",
                            gen.id, delay, gen.scheduled_for,
                        )

            _schedule_generation_task(gen.id, gen.config, delay)
    except Exception as e:
        logger.error("Failed to recover scheduled image generations: %s", e)


# --- LoRA Models ---


def _find_lora_dir() -> Path | None:
    """Find the LoRA directory for the image model.

    Looks up the flux-klein service config to find the model path,
    then checks for a loras/ subdirectory.
    """
    config = _get_config()
    if config is None:
        return None

    # Find the service config for the image model
    svc = None
    for s in config.builtin_services:
        if s.id == _SERVICE_ID:
            svc = s
            break

    if not svc:
        return None

    # Look for model path in registry watched paths
    model_name = svc.model_name
    for watched_path in config.registry.watched_paths:
        candidate = Path(watched_path) / model_name / "loras"
        if candidate.is_dir():
            return candidate

    # Fallback: check common locations
    candidates = [
        Path.home() / "models" / "image" / model_name / "loras",
        Path.home() / "models" / "image" / model_name,
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate

    return None


@router.get("/image/loras")
async def list_loras(limit: int = 50, offset: int = 0):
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
        results.append(LoRAModel(
            name=d.name,
            display_name=meta.get("display_name", d.name),
            trigger_words=meta.get("trigger_words", ""),
            strength=meta.get("recommended_strength", 1.0),
            size_mb=round(model_size, 1),
            description=meta.get("description", ""),
        ))
    return results[offset:offset + limit]


# --- Presets ---


@router.get("/image/presets")
async def list_presets(limit: int = 50, offset: int = 0, db: Database = Depends(get_db)):
    return await db.list_image_presets(limit=limit, offset=offset)


@router.post("/image/presets")
async def create_preset(data: ImagePresetCreateRequest, db: Database = Depends(get_db)):
    preset = await db.save_image_preset(data.name, data.config)
    return {"status": "ok", "preset": preset}


@router.patch("/image/presets/{preset_id}")
async def update_preset(preset_id: str, data: ImagePresetUpdateRequest, db: Database = Depends(get_db)):
    preset = await db.get_image_preset(preset_id)
    if not preset:
        raise HTTPException(404, "Preset not found")
    updated = await db.update_image_preset(preset_id, name=data.name, config=data.config)
    return {"status": "ok", "preset": updated}


@router.delete("/image/presets/{preset_id}")
async def delete_preset(preset_id: str, db: Database = Depends(get_db)):
    await db.delete_image_preset(preset_id)
    return {"status": "ok"}


# --- Generation ---


@router.post("/image/generate")
async def generate_image(
    data: ImageGenerateRequest,
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    stack_config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    config = data.config

    # Check cache for deterministic generations (with seed)
    if config.seed is not None:
        cached = image_cache.get(
            prompt=config.prompt,
            negative_prompt=config.negative_prompt,
            width=config.width,
            height=config.height,
            num_inference_steps=config.num_inference_steps,
            guidance_scale=config.guidance_scale,
            seed=config.seed,
            lora_name=config.lora_name,
            lora_strength=config.lora_strength,
        )
        if cached:
            cached_gen, cached_path = cached
            logger.info("Image cache hit for config with seed=%s", config.seed)
            # Verify the cached file still exists
            if Path(cached_path).exists():
                gen = await db.get_image_generation(cached_gen)
                if gen:
                    return {"status": "completed", "id": cached_gen, "cached": True, "generation": gen}

    # Auto-start the image service if needed
    success, was_running, err = await ensure_service_running(
        _SERVICE_ID, supervisor, db, stack_config, arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint(_SERVICE_ID)
    if not endpoint:
        raise HTTPException(503, f"{_SERVICE_ID} service failed to start")

    generation = await db.save_image_generation(config)

    await db.log_activity(
        "generation",
        f"Image generation started: {config.prompt[:50]}...",
        description=f"Size: {config.width}x{config.height}, Steps: {config.num_inference_steps}",
        service_id=_SERVICE_ID,
        status="info",
        metadata={
            "gen_id": generation.id,
            "width": config.width,
            "height": config.height,
            "steps": config.num_inference_steps,
        },
    )

    gen_dir = GENERATIONS_DIR
    gen_dir.mkdir(exist_ok=True)

    # Track latency metrics
    queued_at = time.monotonic()

    # Capture request ID for propagation into the background task
    req_id = request_id.get()

    task = asyncio.create_task(
        _run_generation(generation.id, config, gen_dir, endpoint, req_id, queued_at)
    )
    _running_generations.add(task)

    def _on_task_done(t: asyncio.Task):
        _running_generations.discard(t)
        if not t.cancelled() and (exc := t.exception()):
            logger.error("Generation task failed: %s", exc)

    task.add_done_callback(_on_task_done)

    result: dict = {"status": "started", "id": generation.id}
    if not was_running:
        result["auto_started"] = _SERVICE_ID
    return result


@router.get("/image/generate/{gen_id}")
async def get_generation_status(gen_id: str, db: Database = Depends(get_db)):
    gen = await db.get_image_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    return gen


@router.get("/image/generate/{gen_id}/image/{index}")
async def get_generation_image(
    gen_id: str,
    index: int,
    format: str = Query(default="", description="Output format: png, jpeg, webp"),
    db: Database = Depends(get_db),
):
    """Get an image file from a generation with optional format conversion."""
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
        # Determine media type from file extension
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
        # Ensure RGB mode for JPEG (no alpha channel support)
        if output_format in ("jpeg", "jpg") and img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.save(buf, format=output_format.upper() if output_format != "jpg" else "JPEG")
        return Response(
            content=buf.getvalue(),
            media_type=format_map[output_format],
            headers={
                "Content-Disposition": f"inline; filename=\"{path.stem}.{output_format}\"",
                "X-Output-Format": output_format,
            },
        )
    except Exception as e:
        logger.error("Image format conversion failed for %s: %s", gen_id, e)
        # Fallback to original file
        return FileResponse(
            str(path),
            media_type="image/png",
            filename=path.name,
            content_disposition_type="inline",
        )


@router.get("/image/generate/{gen_id}/thumbnail/{index}")
async def get_generation_thumbnail(gen_id: str, index: int, db: Database = Depends(get_db)):
    """Get a thumbnail for an image in a generation."""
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

    thumbnail_path = _THUMBNAIL_DIR / f"{gen_id}_{index}.png"

    # Check if thumbnail already exists
    if thumbnail_path.exists():
        return FileResponse(
            str(thumbnail_path),
            media_type="image/png",
            filename=thumbnail_path.name,
        )

    # Generate thumbnail using Pillow
    try:
        img = Image.open(str(path))
        img.thumbnail((256, 256))
        img.save(str(thumbnail_path), "PNG")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return Response(
            content=buf.getvalue(),
            media_type="image/png",
            headers={"X-Thumbnail-Generated": "true"},
        )
    except Exception as e:
        logger.error("Thumbnail generation failed for %s index %d: %s", gen_id, index, e)
        raise HTTPException(500, f"Thumbnail generation failed: {e}")


@router.post("/image/generate/batch")
async def generate_image_batch(
    data: list[ImageGenerateRequest],
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    stack_config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    """Generate multiple images in batch."""
    if not data:
        raise HTTPException(400, "Empty batch request")

    if len(data) > 10:
        raise HTTPException(400, "Maximum batch size is 10")

    # Auto-start the image service if needed
    success, was_running, err = await ensure_service_running(
        _SERVICE_ID, supervisor, db, stack_config, arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint(_SERVICE_ID)
    if not endpoint:
        raise HTTPException(503, f"{_SERVICE_ID} service failed to start")

    results = []
    gen_dir = GENERATIONS_DIR
    gen_dir.mkdir(exist_ok=True)

    for req in data:
        config = req.config
        generation = await db.save_image_generation(config)
        results.append({"id": generation.id, "status": "started"})

        # Capture request ID for propagation
        req_id = request_id.get()

        task = asyncio.create_task(
            _run_generation(generation.id, config, gen_dir, endpoint, req_id)
        )
        _running_generations.add(task)

        def _on_task_done(t: asyncio.Task):
            _running_generations.discard(t)
            if not t.cancelled() and (exc := t.exception()):
                logger.error("Batch generation task failed: %s", exc)

        task.add_done_callback(_on_task_done)

    await db.log_activity(
        "generation",
        f"Batch image generation started: {len(data)} images",
        description=f"Batch of {len(data)} generations",
        service_id=_SERVICE_ID,
        status="info",
        metadata={"batch_size": len(data), "ids": [r["id"] for r in results]},
    )

    return {"batch_id": str(uuid.uuid4())[:8], "generations": results}


@router.post("/image/generate/scheduled")
async def schedule_image_generation(
    data: ImageGenerateRequest,
    scheduled_for: str = Query(..., description="ISO 8601 timestamp for scheduled generation"),
    db: Database = Depends(get_db),
):
    """Schedule an image generation for a future time."""
    try:
        scheduled_time = datetime.fromisoformat(scheduled_for.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(400, "Invalid timestamp format. Use ISO 8601")

    now = datetime.now(timezone.utc)
    if scheduled_time < now:
        raise HTTPException(400, "Scheduled time must be in the future")

    config = data.config

    # Create a generation record with status "scheduled" and persist the scheduled_for time
    scheduled_for_iso = scheduled_time.isoformat()
    generation = await db.save_image_generation(config, scheduled_for=scheduled_for_iso)

    # Calculate delay in seconds
    delay = (scheduled_time - now).total_seconds()

    # Schedule the task
    _schedule_generation_task(generation.id, config, delay)

    await db.log_activity(
        "generation",
        f"Image generation scheduled: {config.prompt[:50]}...",
        description=f"Scheduled for {scheduled_for}",
        service_id=_SERVICE_ID,
        status="info",
        metadata={
            "gen_id": generation.id,
            "scheduled_for": scheduled_for_iso,
            "delay_seconds": delay,
        },
    )

    return {
        "id": generation.id,
        "status": "scheduled",
        "scheduled_for": scheduled_for_iso,
        "delay_seconds": delay,
    }


# --- Shared generation helper (used by image_api.py too) ---


async def _run_generation(
    gen_id: str,
    config: ImageConfig,
    gen_dir: Path,
    runner_base: str,
    req_id: str | None = None,
    queued_at: float | None = None,
):
    """Run image generation in background via the runner's /generate endpoint.

    Args:
        gen_id: Generation ID
        config: Image configuration
        gen_dir: Output directory
        runner_base: Diffusers runner base URL
        req_id: Request ID for tracing
        queued_at: Timestamp when request was queued (for latency metrics)
    """
    if req_id:
        request_id.set(req_id)

    # Track latency
    generation_start = time.monotonic()
    queue_latency = (generation_start - queued_at) if queued_at else 0
    db = _get_db()

    try:
        await asyncio.wait_for(
            _run_generation_inner(gen_id, config, gen_dir, runner_base, queue_latency),
            timeout=600,
        )
    except asyncio.TimeoutError:
        logger.error("Image generation timed out for %s", gen_id)
        await db.update_image_generation_status(gen_id, "failed")
        await db.log_activity(
            "generation",
            "Image generation timed out",
            description=f"Generation {gen_id} exceeded 600s timeout",
            service_id=_SERVICE_ID,
            status="error",
            metadata={
                "gen_id": gen_id,
                "queue_latency_seconds": queue_latency,
                "total_latency_seconds": time.monotonic() - generation_start,
            },
        )
    except Exception as e:
        logger.error("Image generation failed for %s: %s", gen_id, e)
        await db.update_image_generation_status(gen_id, "failed")
        await db.log_activity(
            "generation",
            "Image generation failed",
            description=str(e)[:200],
            service_id=_SERVICE_ID,
            status="error",
            metadata={"gen_id": gen_id},
        )


async def _run_generation_inner(
    gen_id: str,
    config: ImageConfig,
    gen_dir: Path,
    runner_base: str,
    queue_latency: float = 0,
):
    """Inner generation logic, called with a timeout wrapper.

    Args:
        gen_id: Generation ID
        config: Image configuration
        gen_dir: Output directory
        runner_base: Diffusers runner base URL
        queue_latency: Time spent in queue (seconds)
    """
    generation_start = time.monotonic()
    db = _get_db()
    try:
        await db.update_image_generation_status(gen_id, "generating")

        # Expand the prompt with the in-cluster LLM (replaces ERNIE's bundled PE).
        # The stored config.prompt stays the user's original; only the render uses
        # the enhanced text. Falls back to the raw prompt on any failure.
        prompt_text = config.prompt
        if getattr(config, "enhance_prompt", True) and prompt_text.strip():
            enhanced = await enhance_image_prompt(prompt_text, config.width, config.height)
            if enhanced:
                logger.info(
                    "Prompt enhanced for %s (%d -> %d chars)",
                    gen_id, len(prompt_text), len(enhanced),
                )
                prompt_text = enhanced

        payload = {
            "prompt": prompt_text,
            "negative_prompt": config.negative_prompt,
            "width": config.width,
            "height": config.height,
            "num_inference_steps": config.num_inference_steps,
            "guidance_scale": config.guidance_scale,
            "num_images": config.num_images,
            "output_format": config.output_format,
        }
        if config.seed is not None:
            payload["seed"] = config.seed
        if config.lora_name:
            payload["lora_name"] = config.lora_name
            payload["lora_strength"] = config.lora_strength
        if config.scheduler:
            payload["scheduler"] = config.scheduler

        async with httpx.AsyncClient(timeout=600) as client:
            resp = await client.post(
                f"{runner_base}/generate",
                json=payload,
                timeout=600,
            )

            if resp.status_code != 200:
                logger.error(
                    "Diffusers runner returned %d for %s: %s",
                    resp.status_code, gen_id, resp.text[:200],
                )
                await db.update_image_generation_status(gen_id, "failed")
                return

            body = resp.json()
            files = body.get("files", [])

            if not files:
                logger.error("No files in Diffusers response for %s", gen_id)
                await db.update_image_generation_status(gen_id, "failed")
                return

            # Copy output images to generations directory
            image_paths = []
            for i, file_path in enumerate(files):
                src_path = Path(file_path)
                if not src_path.exists():
                    logger.error("Output file not found: %s", src_path)
                    continue

                ext = src_path.suffix or f".{config.output_format}"
                output_name = f"{gen_id}_{i}{ext}" if len(files) > 1 else f"{gen_id}{ext}"
                output_path = gen_dir / output_name
                shutil.copy2(str(src_path), output_path)
                image_paths.append(str(output_path))

            if not image_paths:
                logger.error("No valid output files for %s", gen_id)
                await db.update_image_generation_status(gen_id, "failed")
                return

            generation_complete = time.monotonic()
            generation_latency = generation_complete - generation_start
            total_latency = queue_latency + generation_latency

            # Store latency metrics in metadata
            metadata = {
                "gen_id": gen_id,
                "num_images": len(image_paths),
                "output": str(image_paths[0]),
                "queue_latency_seconds": round(queue_latency, 2),
                "generation_latency_seconds": round(generation_latency, 2),
                "total_latency_seconds": round(total_latency, 2),
            }

            await db.update_image_generation_status(
                gen_id, "completed", image_paths=image_paths,
            )
            await db.log_activity(
                "generation",
                f"Image generation completed: {config.prompt[:50]}...",
                description=f"Size: {config.width}x{config.height}, Time: {total_latency:.1f}s",
                service_id=_SERVICE_ID,
                status="success",
                metadata=metadata,
            )

            # Cache the result if deterministic (seeded)
            if config.seed is not None:
                try:
                    image_cache.put(
                        prompt=config.prompt,
                        negative_prompt=config.negative_prompt,
                        width=config.width,
                        height=config.height,
                        num_inference_steps=config.num_inference_steps,
                        guidance_scale=config.guidance_scale,
                        seed=config.seed,
                        generation_id=gen_id,
                        first_image_path=str(image_paths[0]),
                        lora_name=config.lora_name,
                        lora_strength=config.lora_strength,
                    )
                    logger.info("Cached generation %s with seed=%s", gen_id, config.seed)
                except Exception as e:
                    logger.warning("Failed to cache generation %s: %s", gen_id, e)

            logger.info(
                "Generation %s completed: queue=%.1fs, generation=%.1fs, total=%.1fs",
                gen_id, queue_latency, generation_latency, total_latency,
            )

    except Exception as e:
        logger.error("Image generation failed for %s: %s", gen_id, e)
        await db.update_image_generation_status(gen_id, "failed")


# --- History ---


@router.get("/image/history")
async def list_history(
    starred: bool | None = Query(None, description="Filter by starred status"),
    search: str | None = Query(None, description="Search in prompt"),
    width: int | None = Query(None, description="Filter by width"),
    height: int | None = Query(None, description="Filter by height"),
    date_from: str | None = Query(None, description="ISO date start (YYYY-MM-DD)"),
    date_to: str | None = Query(None, description="ISO date end (YYYY-MM-DD)"),
    status: str | None = Query(None, description="Filter by status (pending, running, completed, failed, scheduled)"),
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
        status=status,
    )


@router.patch("/image/history/{gen_id}")
async def update_history(gen_id: str, data: ImageHistoryUpdateRequest, db: Database = Depends(get_db)):
    gen = await db.get_image_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    await db.update_image_generation(
        gen_id,
        starred=data.starred,
        tags=data.tags,
    )
    return {"status": "ok"}


@router.delete("/image/history/{gen_id}")
async def delete_history(gen_id: str, db: Database = Depends(get_db)):
    gen = await db.get_image_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    # Delete all image files (only those confined to the generations dir).
    for image_path in gen.image_paths:
        try:
            p = assert_within(GENERATIONS_DIR, Path(image_path))
        except ValueError:
            continue
        if p.exists():
            p.unlink()
    # Delete thumbnails
    thumb_pattern = f"{gen_id}_*.png"
    for thumb in _THUMBNAIL_DIR.glob(thumb_pattern):
        thumb.unlink(missing_ok=True)
    await db.delete_image_generation(gen_id)
    return {"status": "ok"}
