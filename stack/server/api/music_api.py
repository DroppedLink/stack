"""External music API with API key authentication.

Provides external access to music generation with key-based auth.
Follows the same patterns as voice_api.py.
"""
import asyncio
import json
import logging
import shutil
import time
import uuid
from datetime import timezone
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, FileResponse
from pydantic import BaseModel, Field

from stack.config import StackConfig
from stack.core.arbiter import Arbiter
from stack.core.autostart import ensure_service_running
from stack.core.audio_processor import convert_format, generate_waveform_png, normalize_volume, apply_fade
from stack.core.lyrics_normalizer import normalize_lyrics
from stack.core.music_cache import music_cache
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.models import MusicConfig, MusicGeneration, LoRAModel
from stack.server.api.auth import require_api_key
from stack.server.api.services import _get_service_endpoint

logger = logging.getLogger("stack.music_api")

router = APIRouter(prefix="/api/v1/music/external", dependencies=[Depends(require_api_key)])

# These are set by init_music_api
_supervisor = None
_db = None
_config = None
_arbiter = None


def init_music_api(supervisor, db, config=None, arbiter=None):
    global _supervisor, _db, _config, _arbiter
    _supervisor = supervisor
    _db = db
    _config = config
    _arbiter = arbiter


def _get_service_endpoint(service_id: str) -> str | None:
    info = _supervisor.get_info(service_id)
    if info and info.process.returncode is None:
        return f"http://localhost:{info.port}"
    return None


def _build_acestep_caption(config: MusicConfig) -> str:
    """Build caption for ACE-Step from config."""
    if config.caption:
        return config.caption
    parts = []
    if config.genre:
        parts.append(config.genre)
    if config.sub_style:
        parts.append(f"in the style of {config.sub_style}")
    if config.mood:
        parts.append(f"{config.mood} mood")
    if config.instrumentation:
        parts.append(f"featuring {config.instrumentation}")
    if config.vocal_description:
        parts.append(f"with {config.vocal_description}")
    return ", ".join(parts) if parts else "Pop music"


async def _run_generation_external(
    gen_id: str,
    config: MusicConfig,
    gen_dir: Path,
    acestep_base: str,
):
    """Run ACE-Step generation for external API."""
    try:
        # Update status to generating
        await _db.update_music_generation_status(gen_id, "generating")

        caption = _build_acestep_caption(config)
        bpm = int(config.tempo) if config.tempo.isdigit() else 120
        duration = max(10, min(config.duration, 600)) if config.duration else 180

        lang_map = {
            "English": "en", "Spanish": "es", "French": "fr", "German": "de",
            "Japanese": "ja", "Korean": "ko", "Chinese": "zh", "Portuguese": "pt",
            "Italian": "it", "Russian": "ru", "Arabic": "ar", "Hindi": "hi",
            "Turkish": "tr", "Thai": "th", "Vietnamese": "vi", "Indonesian": "id",
            "Dutch": "nl", "Polish": "pl", "Swedish": "sv", "Czech": "cs",
        }
        vocal_lang = lang_map.get(config.language, "unknown")

        # Normalize lyrics
        if config.instrumental:
            lyrics = "[Instrumental]"
        else:
            lyrics = config.lyrics or ""
            if lyrics:
                try:
                    lyrics = normalize_lyrics(lyrics)
                    logger.debug("Lyrics normalized for external generation %s", gen_id)
                except Exception as e:
                    logger.warning("Lyrics normalization failed: %s", e)

        key_map = {"4/4": "4", "3/4": "3", "6/8": "6", "2/4": "2"}

        async with httpx.AsyncClient(timeout=600) as client:
            resp = await client.post(
                f"{acestep_base}/generate",
                json={
                    "caption": caption,
                    "lyrics": lyrics,
                    "bpm": bpm,
                    "duration": duration,
                    "language": vocal_lang,
                    "batch_size": 1,
                    "key": config.key,
                    "time_signature": key_map.get(config.time_signature, config.time_signature.replace("/", "") if config.time_signature else ""),
                    "inference_steps": config.inference_steps,
                    "guidance_scale": config.guidance_scale,
                    "negative_prompt": config.negative_prompt,
                    "solver": config.solver,
                    "bitrate": config.bitrate,
                    "lora_name": config.lora_name,
                    "lora_strength": config.lora_strength,
                },
                timeout=600,
            )

            if resp.status_code != 200:
                logger.error("ACE-Step runner returned %d for external %s: %s", resp.status_code, gen_id, resp.text[:200])
                await _db.update_music_generation_status(gen_id, "failed")
                return

            body = resp.json()
            files = body.get("files", [])

            if not files:
                logger.error("No files in ACE-Step response for external %s", gen_id)
                await _db.update_music_generation_status(gen_id, "failed")
                return

            src_path = Path(files[0])
            if not src_path.exists():
                logger.error("Output file not found: %s", src_path)
                await _db.update_music_generation_status(gen_id, "failed")
                return

            output_path = gen_dir / f"{gen_id}.mp3"
            shutil.copy2(str(src_path), output_path)

            # Post-processing: normalize volume
            try:
                normalized_path = await normalize_volume(str(output_path))
                if Path(normalized_path).exists():
                    shutil.move(normalized_path, str(output_path))
                    logger.info("Applied volume normalization to external %s", gen_id)
            except Exception as e:
                logger.warning("Volume normalization failed for external %s: %s", gen_id, e)

            # Post-processing: fade in/out
            fade_in = getattr(config, 'fade_in', 0.0)
            fade_out = getattr(config, 'fade_out', 0.0)
            if fade_in > 0 or fade_out > 0:
                try:
                    faded_path = await apply_fade(str(output_path), fade_in, fade_out)
                    if Path(faded_path).exists() and str(faded_path) != str(output_path):
                        shutil.move(str(faded_path), str(output_path))
                        logger.info("Applied fade in/out to external %s", gen_id)
                except Exception as e:
                    logger.warning("Fade processing failed for external %s: %s", gen_id, e)

            # Update DB with completed status
            await _db.update_music_generation_status(gen_id, "completed", str(output_path))
            logger.info("External generation %s completed: %s", gen_id, output_path)

            # Cache if seeded
            if config.seed is not None:
                try:
                    music_cache.put(
                        caption=config.caption or "",
                        lyrics=config.lyrics or "",
                        bpm=bpm,
                        duration=duration,
                        key=config.key or "",
                        time_signature=config.time_signature or "",
                        seed=config.seed,
                        generation_id=gen_id,
                        audio_path=str(output_path),
                        lora_name=config.lora_name or None,
                        lora_strength=config.lora_strength,
                    )
                    logger.info("Cached external generation %s", gen_id)
                except Exception as e:
                    logger.warning("Failed to cache external generation %s: %s", gen_id, e)

    except Exception as e:
        logger.error("External generation failed for %s: %s", gen_id, e)
        await _db.update_music_generation_status(gen_id, "failed")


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
async def health_check():
    """Check health of the music generation service."""
    endpoint = _get_service_endpoint("ace-step")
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
    # Import from the internal music API to reuse logic
    from stack.server.api.music import _find_lora_dir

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
async def external_generate(req: ExternalGenerateRequest):
    """Generate music with the given configuration."""
    # Auto-start ACE-Step if needed
    if _config and _arbiter:
        success, _was_running, err = await ensure_service_running(
            "ace-step", _supervisor, _db, _config, _arbiter,
        )
        if not success:
            raise HTTPException(503, err)

    endpoint = _get_service_endpoint("ace-step")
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
                gen = await _db.get_music_generation(cached_gen)
                if gen:
                    return {"id": cached_gen, "status": "completed", "cached": True}

    # Create generation in database
    generation = await _db.save_music_generation(req.config)

    # Start generation in background
    gen_dir = Path("generations")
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
async def get_generation(gen_id: str):
    """Get status of a generation."""
    gen = await _db.get_music_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    return gen


@router.get("/generate/{gen_id}/audio")
async def get_generation_audio(
    gen_id: str,
    output_format: str = Query(default="mp3", description="Audio format: wav, mp3, ogg, flac"),
):
    """Get generation audio with format conversion."""
    gen = await _db.get_music_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    if not gen.audio_path:
        raise HTTPException(404, "Audio not yet available")

    path = Path(gen.audio_path)
    if not path.exists():
        raise HTTPException(404, "Audio file not found")

    # Handle format conversion
    format_map = {
        "wav": "audio/wav",
        "mp3": "audio/mpeg",
        "ogg": "audio/ogg",
        "flac": "audio/flac",
    }

    if output_format not in format_map:
        raise HTTPException(422, f"Unsupported format '{output_format}'. Use: wav, mp3, ogg, flac")

    # If requested format matches source, serve directly
    if output_format == "mp3" and path.suffix == ".mp3":
        return FileResponse(
            str(path),
            media_type="audio/mpeg",
            filename=path.name,
            content_disposition_type="inline",
        )

    # Convert to requested format
    try:
        audio_bytes = await convert_format(path, output_format)
        return Response(
            content=audio_bytes,
            media_type=format_map[output_format],
            headers={
                "Content-Disposition": f"inline; filename=\"{path.stem}.{output_format}\"",
            },
        )
    except Exception as e:
        logger.error("Audio conversion failed for %s: %s", gen_id, e)
        raise HTTPException(500, f"Audio conversion failed: {e}")


@router.get("/generate/{gen_id}/waveform")
async def get_generation_waveform(gen_id: str):
    """Get waveform visualization as PNG."""
    gen = await _db.get_music_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    if not gen.audio_path:
        raise HTTPException(404, "Audio not yet available")

    path = Path(gen.audio_path)
    if not path.exists():
        raise HTTPException(404, "Audio file not found")

    waveform_dir = Path("generations/waveforms")
    waveform_dir.mkdir(parents=True, exist_ok=True)
    waveform_path = waveform_dir / f"{gen_id}.png"

    # Check if waveform already exists
    if waveform_path.exists():
        return FileResponse(
            str(waveform_path),
            media_type="image/png",
            filename=waveform_path.name,
        )

    # Generate waveform
    try:
        waveform_bytes = await generate_waveform_png(path)
        waveform_path.write_bytes(waveform_bytes)
        return Response(
            content=waveform_bytes,
            media_type="image/png",
        )
    except Exception as e:
        logger.error("Waveform generation failed for %s: %s", gen_id, e)
        raise HTTPException(500, f"Waveform generation failed: {e}")


@router.post("/generate/batch")
async def external_generate_batch(req: ExternalBatchRequest):
    """Generate multiple music tracks in batch."""
    if not req.generations:
        raise HTTPException(400, "Empty batch request")

    if len(req.generations) > 10:
        raise HTTPException(400, "Maximum batch size is 10")

    # Auto-start ACE-Step if needed
    if _config and _arbiter:
        success, _was_running, err = await ensure_service_running(
            "ace-step", _supervisor, _db, _config, _arbiter,
        )
        if not success:
            raise HTTPException(503, err)

    endpoint = _get_service_endpoint("ace-step")
    if not endpoint:
        raise HTTPException(503, "ACE-Step service is not running")

    results = []
    gen_dir = Path("generations")
    gen_dir.mkdir(exist_ok=True)

    for config in req.generations:
        generation = await _db.save_music_generation(config)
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
):
    """List music generations with search and filter support."""
    results = await _db.list_music_generations(
        starred_only=bool(starred),
        limit=limit,
        offset=offset,
    )

    # Client-side filtering
    if search or genre or tags or date_from or date_to:
        filtered = []
        tag_filter_list = [t.strip() for t in tags.split(",")] if tags else None

        for gen in results:
            if search:
                search_lower = search.lower()
                searchable = f"{gen.config.title or ''} {gen.config.genre or ''} {gen.config.lyrics or ''}".lower()
                if search_lower not in searchable:
                    continue

            if genre and gen.config.genre != genre:
                continue

            if tag_filter_list:
                if not any(t in gen.tags for t in tag_filter_list):
                    continue

            if date_from or date_to:
                from datetime import datetime
                try:
                    created_date = datetime.fromisoformat(gen.created_at or "").replace(tzinfo=timezone.utc)
                    if date_from:
                        start = datetime.fromisoformat(date_from).replace(tzinfo=timezone.utc)
                        if created_date < start:
                            continue
                    if date_to:
                        end = datetime.fromisoformat(date_to).replace(tzinfo=timezone.utc, hour=23, minute=59, second=59)
                        if created_date > end:
                            continue
                except ValueError:
                    pass

            filtered.append(gen)

        results = filtered

    return results
