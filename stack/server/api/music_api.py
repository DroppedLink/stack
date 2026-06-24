"""External music API with API key authentication.

Provides external access to music generation with key-based auth.
Follows the same patterns as voice_api.py.
"""
import asyncio
import uuid
import logging
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from stack.config import StackConfig
from stack.core.paths import GENERATIONS_DIR, assert_within
from stack.core.arbiter import Arbiter
from stack.core.autostart import ensure_service_running
from stack.core.lora import scan_loras
from stack.core.media_serving import convert_or_serve_audio, serve_waveform
from stack.core.music_cache import music_cache
from stack.core.music_generation import run_acestep_generation
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.models import MusicConfig
from stack.server.api.auth import require_api_key
from stack.server.api.services import _get_service_endpoint
from stack.server.dependencies import _get_db, get_arbiter, get_config, get_db, get_supervisor

logger = logging.getLogger("stack.music_api")

router = APIRouter(prefix="/api/v1/music/external", dependencies=[Depends(require_api_key)])

def init_music_api(*args, **kwargs):  # back-compat no-op; deps come via Depends()/app.state
    pass


async def _run_generation_external(
    gen_id: str,
    config: MusicConfig,
    gen_dir,
    acestep_base: str,
):
    """Run ACE-Step generation for the external API.

    Thin wrapper around the shared ``run_acestep_generation`` core, applying the
    same 600s timeout as the internal path. Previously this path had neither a
    timeout nor completion logging; routing it through the shared core (with the
    ``asyncio.wait_for`` guard) closes that drift.
    """
    db = _get_db()
    try:
        await asyncio.wait_for(
            run_acestep_generation(db, gen_id, config, gen_dir, acestep_base),
            timeout=600,
        )
    except asyncio.TimeoutError:
        logger.error("External music generation timed out for %s", gen_id)
        await db.update_music_generation_status(gen_id, "failed")
    except Exception as e:
        logger.error("External generation failed for %s: %s", gen_id, e)
        await db.update_music_generation_status(gen_id, "failed")


# --- Request Models ---


class ExternalGenerateRequest(BaseModel):
    """Request body for external music generation."""

    config: MusicConfig = Field(
        default_factory=MusicConfig,
        description="Music generation configuration",
    )


class ExternalBatchRequest(BaseModel):
    """Request body for batch music generation."""

    generations: list[MusicConfig] = Field(
        ...,
        min_length=1,
        max_length=10,
        description="List of music configurations (max 10)",
    )


# --- Endpoints ---


@router.get("/health")
async def health_check(supervisor: Supervisor = Depends(get_supervisor)):
    """Check health of the music generation service."""
    endpoint = _get_service_endpoint("ace-step", supervisor)
    if not endpoint:
        return {"status": "unavailable", "service": "ace-step", "message": "Service not running"}

    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(f"{endpoint}/health")
            if resp.status_code == 200:
                return resp.json()
    except Exception as e:
        logger.error("Health check failed: %s", e)

    return {"status": "error", "service": "ace-step"}


@router.get("/loras")
async def list_loras():
    """List available LoRA style models."""
    # Import from the internal music API to reuse the LoRA directory discovery.
    from stack.server.api.music import _find_lora_dir

    return scan_loras(_find_lora_dir())


@router.post("/generate")
async def external_generate(
    req: ExternalGenerateRequest,
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    stack_config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    """Generate music with the given configuration."""
    # Auto-start ACE-Step if needed
    success, _was_running, err = await ensure_service_running(
        "ace-step", supervisor, db, stack_config, arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("ace-step", supervisor)
    if not endpoint:
        raise HTTPException(503, "ACE-Step service is not running")

    # Check cache first for seeded generations
    if req.config.seed is not None:
        cached = music_cache.get(
            caption=req.config.caption or "",
            lyrics=req.config.lyrics or "",
            bpm=int(req.config.tempo) if req.config.tempo.isdigit() else 120,
            duration=req.config.duration,
            key=req.config.key or "",
            time_signature=req.config.time_signature or "",
            seed=req.config.seed,
            lora_name=req.config.lora_name or None,
            lora_strength=req.config.lora_strength,
        )
        if cached:
            cached_gen, cached_path = cached
            if Path(cached_path).exists():
                gen = await db.get_music_generation(cached_gen)
                if gen:
                    return {"id": cached_gen, "status": "completed", "cached": True}

    # Create generation in database
    generation = await db.save_music_generation(req.config)

    # Start generation in background
    gen_dir = GENERATIONS_DIR
    gen_dir.mkdir(exist_ok=True)

    task = asyncio.create_task(
        _run_generation_external(generation.id, req.config, gen_dir, endpoint)
    )

    return {
        "id": generation.id,
        "status": "started",
        "config": req.config.model_dump(),
    }


@router.get("/generate/{gen_id}")
async def get_generation(gen_id: str, db: Database = Depends(get_db)):
    """Get status of a generation."""
    gen = await db.get_music_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    return gen


@router.get("/generate/{gen_id}/audio")
async def get_generation_audio(
    gen_id: str,
    output_format: str = Query(default="mp3", description="Audio format: wav, mp3, ogg, flac"),
    db: Database = Depends(get_db),
):
    """Get generation audio with format conversion."""
    gen = await db.get_music_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    if not gen.audio_path:
        raise HTTPException(404, "Audio not yet available")

    try:
        path = assert_within(GENERATIONS_DIR, Path(gen.audio_path))
    except ValueError:
        raise HTTPException(404, "Audio file not found")
    if not path.exists():
        raise HTTPException(404, "Audio file not found")

    return await convert_or_serve_audio(path, output_format, fallback_on_error=False)


@router.get("/generate/{gen_id}/waveform")
async def get_generation_waveform(gen_id: str, db: Database = Depends(get_db)):
    """Get waveform visualization as PNG."""
    gen = await db.get_music_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    if not gen.audio_path:
        raise HTTPException(404, "Audio not yet available")

    try:
        path = assert_within(GENERATIONS_DIR, Path(gen.audio_path))
    except ValueError:
        raise HTTPException(404, "Audio file not found")
    if not path.exists():
        raise HTTPException(404, "Audio file not found")

    return await serve_waveform(path, GENERATIONS_DIR / "waveforms", gen_id)


@router.post("/generate/batch")
async def external_generate_batch(
    req: ExternalBatchRequest,
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    stack_config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    """Generate multiple music tracks in batch."""
    if not req.generations:
        raise HTTPException(400, "Empty batch request")

    if len(req.generations) > 10:
        raise HTTPException(400, "Maximum batch size is 10")

    # Auto-start ACE-Step if needed
    success, _was_running, err = await ensure_service_running(
        "ace-step", supervisor, db, stack_config, arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("ace-step", supervisor)
    if not endpoint:
        raise HTTPException(503, "ACE-Step service is not running")

    results = []
    gen_dir = GENERATIONS_DIR
    gen_dir.mkdir(exist_ok=True)

    for config in req.generations:
        generation = await db.save_music_generation(config)
        results.append({"id": generation.id, "status": "started"})

        task = asyncio.create_task(
            _run_generation_external(generation.id, config, gen_dir, endpoint)
        )

    return {
        "batch_id": str(uuid.uuid4())[:8],
        "generations": results,
    }


@router.get("/history")
async def list_history(
    starred: bool | None = Query(None, description="Filter by starred status"),
    search: str | None = Query(None, description="Search in title/genre/lyrics"),
    genre: str | None = Query(None, description="Filter by genre"),
    tags: str | None = Query(None, description="Filter by tags (comma-separated)"),
    date_from: str | None = Query(None, description="ISO date start (YYYY-MM-DD)"),
    date_to: str | None = Query(None, description="ISO date end (YYYY-MM-DD)"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Database = Depends(get_db),
):
    """List music generations with SQL-level search and filter support."""
    tag_list = [t.strip() for t in tags.split(",")] if tags else None
    return await db.list_music_generations(
        starred_only=bool(starred),
        limit=limit,
        offset=offset,
        search=search,
        genre=genre,
        tags=tag_list,
        date_from=date_from,
        date_to=date_to,
    )
