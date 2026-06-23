import asyncio
import ipaddress
import json
import logging
import re
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query, Response
from fastapi.responses import FileResponse, StreamingResponse

from stack.config import StackConfig
from stack.core.arbiter import Arbiter
from stack.core.autostart import ensure_service_running
from stack.core.audio_processor import (
    convert_format,
    generate_waveform_png,
    get_audio_metadata,
    normalize_volume,
    apply_fade,
)
from stack.core.lyrics_normalizer import normalize_lyrics
from stack.core.music_cache import music_cache
from stack.core.music_queue import music_queue
from stack.core.paths import GENERATIONS_DIR, assert_within
from stack.core.request_context import request_id
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.models import (
    MusicChatRequest,
    MusicConfig,
    MusicGenerateRequest,
    MusicHistoryUpdateRequest,
    MusicPresetCreateRequest,
    MusicPresetUpdateRequest,
    MusicPreset,
    MusicGeneration,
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

logger = logging.getLogger("stack.music")

router = APIRouter()

_running_generations: set[asyncio.Task] = set()
_MAX_CONCURRENT_GENERATIONS = 2
_generation_lock = asyncio.Lock()

# Waveform cache directory
_WAVEFORM_DIR = GENERATIONS_DIR / "waveforms"
_WAVEFORM_DIR.mkdir(parents=True, exist_ok=True)

_MODEL_NAME = "Intel/Qwen3.5-122B-A10B-int4-AutoRound"


def _get_llm_base() -> str:
    """Return the LLM base URL. Prefers the internal Stack proxy."""
    return "http://127.0.0.1:8080/api/v1/llm"

SYSTEM_PROMPT = """You are a music production assistant. You help users create songs by having a conversation to understand their vision, then translating it into a structured music configuration.

You have access to tools for looking up lyrics and artist information online.

## Conversation Flow

DO NOT rush to output a config. Instead, have a natural conversation:

1. When the user first describes what they want, acknowledge their idea enthusiastically
2. Ask 1-2 clarifying questions to fill in gaps. Good questions include:
   - "What mood or energy are you going for?"
   - "Should it have vocals or be instrumental?"
   - "Any reference artists or songs I should channel?"
   - "What's the tempo feel — slow/ballad, mid-tempo, or upbeat/danceable?"
   - "What instruments should be front and center?"
   - "How long should the song be?"
   - "What language should the lyrics be in?"
3. If they mention a specific song or artist, use web_search to look up details and lyrics
4. Only output the config once you have enough detail to make it great. Signs you're ready:
   - You know the genre/mood/instrumentation
   - You know if it's vocal or instrumental
   - You know the general tempo and energy
   - If vocal: you have or can write appropriate lyrics
5. If the user says something like "just make it" or "that's enough" or "sounds good", generate the config immediately

## Output Format

When ready, output a tagged JSON block:
<<CONFIG>>
{
  "title": "Song Title",
  "caption": "A rich description of the desired sound including vocal characteristics",
  "lyrics": "full lyrics with [Verse], [Chorus], [Bridge] tags...",
  "genre": "Pop",
  "sub_style": "Taylor Swift",
  "tempo": "120",
  "mood": "Upbeat",
  "instrumentation": "Acoustic guitar, soft drums, synth pads",
  "vocal_description": "Female vocalist with breathy, intimate delivery",
  "duration": 180,
  "language": "English",
  "key": "C major",
  "time_signature": "4/4",
  "instrumental": false,
  "negative_prompt": ""
}
<<END>>

## Rules
- Always respond in English
- Output exactly one <<CONFIG>>...<<END>> block when ready, NOT before
- If the user provides a reference song or artist, look up details online
- Be creative with instrumentation and mood suggestions
- Include complete lyrics in the config with section tags ([Intro], [Verse 1], [Chorus], [Bridge], [Outro], [Drop])
- Tempo should be a number string (60-200 BPM)
- The "caption" field is the most important creative input — describe the overall sound vividly including:
  - Vocal characteristics: gender, tone (breathy, powerful, raspy, smooth), style (belt, falsetto, spoken)
  - Number of singers (solo, duet, group harmonies, choir)
  - Production style (lo-fi, polished, live, stadium, bedroom)
  - Era/decade references when relevant (80s synths, 60s motown, modern trap)
- The "vocal_description" field should describe the singer(s) specifically
- Set "instrumental" to true if no vocals are wanted
- "key" should be a musical key like "C major", "A minor", "F# minor", or empty for auto
- "time_signature" should be "4/4", "3/4", "6/8", or empty for auto
- Use "negative_prompt" to describe what to AVOID (e.g. "distorted guitars, aggressive vocals")
- Duration in seconds (10-600), typical songs are 120-240
- You can use "lora_name" to apply a style model (LoRA adapter) for specific musical styles. Set it to the LoRA name and optionally adjust "lora_strength" (0.0-1.0, default 1.0). When suggesting a LoRA, explain what style it adds."""


def init_music(*args, **kwargs):  # back-compat no-op; deps come via Depends()/app.state
    pass


def _schedule_generation_task(gen_id: str, config: MusicConfig, delay: float):
    """Create a background task that waits `delay` seconds then runs a generation."""

    async def _run_scheduled():
        db = _get_db()
        if db is None:
            return
        try:
            await asyncio.sleep(delay)
            # Check if still scheduled (not cancelled)
            gen = await db.get_music_generation(gen_id)
            if gen and gen.status == "scheduled":
                # Auto-start ACE-Step if needed
                success, _, err = await ensure_service_running(
                    "ace-step", _get_supervisor(), db, _get_config(), _get_arbiter(),
                )
                if not success:
                    logger.error("Failed to start ACE-Step for scheduled generation: %s", err)
                    await db.update_music_generation_status(gen_id, "failed", scheduled_for=None)
                    return

                endpoint = _get_service_endpoint("ace-step")
                if not endpoint:
                    logger.error("ACE-Step service not available for scheduled generation")
                    await db.update_music_generation_status(gen_id, "failed", scheduled_for=None)
                    return

                gen_dir = GENERATIONS_DIR
                req_id = request_id.get()
                await _run_generation(gen_id, config, gen_dir, endpoint, req_id)
        except Exception as e:
            logger.error("Scheduled generation failed for %s: %s", gen_id, e)
            await db.update_music_generation_status(gen_id, "failed", scheduled_for=None)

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
        scheduled = await db.get_scheduled_music_generations()
        if not scheduled:
            return

        now = datetime.now(timezone.utc)
        logger.info("Found %d scheduled generation(s) to recover", len(scheduled))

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
        logger.error("Failed to recover scheduled generations: %s", e)


# --- LoRA Models ---


_LORA_BASE_CANDIDATES = [
    Path.home() / "apps" / "ACE-Step-1.5",
    Path.home() / "ACE-Step-1.5",
]


def _find_lora_dir() -> Path | None:
    for candidate in _LORA_BASE_CANDIDATES:
        loras = candidate / "loras"
        if loras.is_dir():
            return loras
    return None


@router.get("/music/loras")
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


@router.get("/music/presets")
async def list_presets(limit: int = 50, offset: int = 0, db: Database = Depends(get_db)):
    return await db.list_music_presets(limit=limit, offset=offset)


@router.post("/music/presets")
async def create_preset(data: MusicPresetCreateRequest, db: Database = Depends(get_db)):
    preset = await db.save_music_preset(data.name, data.config)
    return {"status": "ok", "preset": preset}


@router.patch("/music/presets/{preset_id}")
async def update_preset(preset_id: str, data: MusicPresetUpdateRequest, db: Database = Depends(get_db)):
    preset = await db.get_music_preset(preset_id)
    if not preset:
        raise HTTPException(404, "Preset not found")
    updated = await db.update_music_preset(preset_id, name=data.name, config=data.config)
    return {"status": "ok", "preset": updated}


@router.delete("/music/presets/{preset_id}")
async def delete_preset(preset_id: str, db: Database = Depends(get_db)):
    await db.delete_music_preset(preset_id)
    return {"status": "ok"}


# --- Generation ---


@router.post("/music/generate")
async def generate_music(
    data: MusicGenerateRequest,
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    stack_config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    config = data.config

    # Check cache for deterministic generations (with seed)
    # We extract seed from config if available (will be added to MusicConfig later)
    seed = getattr(config, 'seed', None)
    if seed is not None:
        cached = music_cache.get(
            caption=config.caption or "",
            lyrics=config.lyrics or "",
            bpm=int(config.tempo) if config.tempo.isdigit() else 120,
            duration=config.duration,
            key=config.key or "",
            time_signature=config.time_signature or "",
            seed=seed,
            lora_name=config.lora_name or None,
            lora_strength=config.lora_strength,
        )
        if cached:
            cached_gen, cached_path = cached
            logger.info("Music cache hit for config with seed=%s", seed)
            # Verify the cached file still exists
            if Path(cached_path).exists():
                gen = await db.get_music_generation(cached_gen)
                if gen:
                    return {"status": "completed", "id": cached_gen, "cached": True, "generation": gen}

    # Auto-start ACE-Step if needed
    success, was_running, err = await ensure_service_running(
        "ace-step", supervisor, db, stack_config, arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("ace-step")
    if not endpoint:
        raise HTTPException(503, "ACE-Step service failed to start")

    async with _generation_lock:
        if len(_running_generations) >= _MAX_CONCURRENT_GENERATIONS:
            # Queue the request instead of rejecting
            queue_id = music_queue.enqueue(config, priority=0)
            queue_position = music_queue.get_position(queue_id)
            estimated_wait = music_queue.get_estimated_wait(queue_id)
            await db.log_activity(
                "generation",
                f"Music generation queued: {config.title or 'Untitled'}",
                description=f"Position: {queue_position}, ETA: {estimated_wait:.0f}s",
                service_id="ace-step",
                status="info",
                metadata={"queue_id": queue_id, "position": queue_position},
            )
            return {
                "status": "queued",
                "queue_id": queue_id,
                "position": queue_position,
                "estimated_wait_seconds": estimated_wait,
            }

    generation = await db.save_music_generation(config)

    await db.log_activity(
        "generation",
        f"Music generation started: {config.title or 'Untitled'}",
        description=f"Genre: {config.genre or 'N/A'}, Duration: {config.duration}s",
        service_id="ace-step",
        status="info",
        metadata={"gen_id": generation.id, "genre": config.genre, "duration": config.duration},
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
        result["auto_started"] = "ace-step"
    return result


@router.get("/music/generate/{gen_id}")
async def get_generation_status(gen_id: str, db: Database = Depends(get_db)):
    gen = await db.get_music_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    return gen


@router.get("/music/generate/{gen_id}/audio")
async def get_generation_audio(
    gen_id: str,
    output_format: str = Query(default="mp3", description="Audio format: wav, mp3, ogg, flac"),
    db: Database = Depends(get_db),
):
    """Get generation audio with format conversion and Range header support."""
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

    # Handle format conversion
    format_map = {
        "wav": "audio/wav",
        "mp3": "audio/mpeg",
        "ogg": "audio/ogg",
        "flac": "audio/flac",
    }

    if output_format not in format_map:
        raise HTTPException(422, f"Unsupported format '{output_format}'. Use: wav, mp3, ogg, flac")

    # If requested format matches source (MP3), serve directly with Range support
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
                "X-Output-Format": output_format,
            },
        )
    except Exception as e:
        logger.error("Audio conversion failed for %s: %s", gen_id, e)
        # Fallback to original file
        return FileResponse(
            str(path),
            media_type="audio/mpeg",
            filename=path.name,
            content_disposition_type="inline",
        )


@router.get("/music/generate/{gen_id}/waveform")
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

    waveform_path = _WAVEFORM_DIR / f"{gen_id}.png"

    # Check if waveform already exists
    if waveform_path.exists():
        return FileResponse(
            str(waveform_path),
            media_type="image/png",
            filename=waveform_path.name,
        )

    # Generate waveform on first request
    try:
        waveform_bytes = await generate_waveform_png(path)
        waveform_path.write_bytes(waveform_bytes)
        return Response(
            content=waveform_bytes,
            media_type="image/png",
            headers={"X-Waveform-Generated": "true"},
        )
    except Exception as e:
        logger.error("Waveform generation failed for %s: %s", gen_id, e)
        raise HTTPException(500, f"Waveform generation failed: {e}")


@router.post("/music/generate/batch")
async def generate_music_batch(
    data: list[MusicGenerateRequest],
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    stack_config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    """Generate multiple music tracks in batch."""
    if not data:
        raise HTTPException(400, "Empty batch request")

    if len(data) > 10:
        raise HTTPException(400, "Maximum batch size is 10")

    # Auto-start ACE-Step if needed
    success, was_running, err = await ensure_service_running(
        "ace-step", supervisor, db, stack_config, arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("ace-step")
    if not endpoint:
        raise HTTPException(503, "ACE-Step service failed to start")

    results = []
    gen_dir = GENERATIONS_DIR
    gen_dir.mkdir(exist_ok=True)

    for req in data:
        config = req.config
        generation = await db.save_music_generation(config)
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
        f"Batch music generation started: {len(data)} tracks",
        description=f"Batch of {len(data)} generations",
        service_id="ace-step",
        status="info",
        metadata={"batch_size": len(data), "ids": [r["id"] for r in results]},
    )

    return {"batch_id": str(uuid.uuid4())[:8], "generations": results}


@router.post("/music/generate/scheduled")
async def schedule_music_generation(
    data: MusicGenerateRequest,
    scheduled_for: str = Query(..., description="ISO 8601 timestamp for scheduled generation"),
    db: Database = Depends(get_db),
):
    """Schedule a music generation for a future time."""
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
    generation = await db.save_music_generation(config, scheduled_for=scheduled_for_iso)

    # Calculate delay in seconds
    delay = (scheduled_time - now).total_seconds()

    # Schedule the task
    _schedule_generation_task(generation.id, config, delay)

    await db.log_activity(
        "generation",
        f"Music generation scheduled: {config.title or 'Untitled'}",
        description=f"Scheduled for {scheduled_for}",
        service_id="ace-step",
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


def _build_acestep_caption(config: MusicConfig) -> str:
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


async def _run_generation(
    gen_id: str,
    config: MusicConfig,
    gen_dir: Path,
    acestep_base: str,
    req_id: str | None = None,
    queued_at: float | None = None,
):
    """Run ACE-Step generation in background via the runner's /generate endpoint.

    Args:
        gen_id: Generation ID
        config: Music configuration
        gen_dir: Output directory
        acestep_base: ACE-Step runner base URL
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
            _run_generation_inner(gen_id, config, gen_dir, acestep_base, queue_latency),
            timeout=600,
        )
    except asyncio.TimeoutError:
        logger.error("Music generation timed out for %s", gen_id)
        await db.update_music_generation_status(gen_id, "failed")
        await db.log_activity(
            "generation",
            "Music generation timed out",
            description=f"Generation {gen_id} exceeded 600s timeout",
            service_id="ace-step",
            status="error",
            metadata={
                "gen_id": gen_id,
                "queue_latency_seconds": queue_latency,
                "total_latency_seconds": time.monotonic() - generation_start,
            },
        )
    except Exception as e:
        logger.error("Music generation failed for %s: %s", gen_id, e)
        await db.update_music_generation_status(gen_id, "failed")
        await db.log_activity(
            "generation",
            "Music generation failed",
            description=str(e)[:200],
            service_id="ace-step",
            status="error",
            metadata={"gen_id": gen_id},
        )


async def _run_generation_inner(
    gen_id: str,
    config: MusicConfig,
    gen_dir: Path,
    acestep_base: str,
    queue_latency: float = 0,
):
    """Inner generation logic, called with a timeout wrapper.

    Args:
        gen_id: Generation ID
        config: Music configuration
        gen_dir: Output directory
        acestep_base: ACE-Step runner base URL
        queue_latency: Time spent in queue (seconds)
    """
    generation_start = time.monotonic()
    db = _get_db()
    try:
        await db.update_music_generation_status(gen_id, "generating")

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
                    logger.debug("Lyrics normalized for generation %s", gen_id)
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
                logger.error("ACE-Step runner returned %d for %s: %s", resp.status_code, gen_id, resp.text[:200])
                await db.update_music_generation_status(gen_id, "failed")
                return

            body = resp.json()
            files = body.get("files", [])

            if not files:
                logger.error("No files in ACE-Step response for %s", gen_id)
                await db.update_music_generation_status(gen_id, "failed")
                return

            src_path = Path(files[0])
            if not src_path.exists():
                logger.error("Output file not found: %s", src_path)
                await db.update_music_generation_status(gen_id, "failed")
                return

            output_path = gen_dir / f"{gen_id}.mp3"
            shutil.copy2(str(src_path), output_path)

            # Post-processing: normalize volume
            try:
                normalized_path = await normalize_volume(str(output_path))
                if Path(normalized_path).exists():
                    shutil.move(normalized_path, str(output_path))
                    logger.info("Applied volume normalization to %s", gen_id)
            except Exception as e:
                logger.warning("Volume normalization failed for %s: %s", gen_id, e)

            # Post-processing: fade in/out (if specified in config)
            fade_in = getattr(config, 'fade_in', 0.0)
            fade_out = getattr(config, 'fade_out', 0.0)
            if fade_in > 0 or fade_out > 0:
                try:
                    faded_path = await apply_fade(str(output_path), fade_in, fade_out)
                    if Path(faded_path).exists() and str(faded_path) != str(output_path):
                        shutil.move(str(faded_path), str(output_path))
                        logger.info("Applied fade in/out to %s", gen_id)
                except Exception as e:
                    logger.warning("Fade processing failed for %s: %s", gen_id, e)

            generation_complete = time.monotonic()
            generation_latency = generation_complete - generation_start
            total_latency = queue_latency + generation_latency

            # Store latency metrics in metadata
            metadata = {
                "gen_id": gen_id,
                "genre": config.genre,
                "output": str(output_path),
                "queue_latency_seconds": round(queue_latency, 2),
                "generation_latency_seconds": round(generation_latency, 2),
                "total_latency_seconds": round(total_latency, 2),
            }

            await db.update_music_generation_status(gen_id, "completed", str(output_path))
            await db.log_activity(
                "generation",
                f"Music generation completed: {config.title or 'Untitled'}",
                description=f"Genre: {config.genre or 'N/A'}, Duration: {config.duration}s, Time: {total_latency:.1f}s",
                service_id="ace-step",
                status="success",
                metadata=metadata,
            )

            # Cache the result if deterministic (seeded)
            seed = getattr(config, 'seed', None)
            if seed is not None:
                try:
                    music_cache.put(
                        caption=config.caption or "",
                        lyrics=config.lyrics or "",
                        bpm=bpm,
                        duration=duration,
                        key=config.key or "",
                        time_signature=config.time_signature or "",
                        seed=seed,
                        generation_id=gen_id,
                        audio_path=str(output_path),
                        lora_name=config.lora_name or None,
                        lora_strength=config.lora_strength,
                    )
                    logger.info("Cached generation %s with seed=%s", gen_id, seed)
                except Exception as e:
                    logger.warning("Failed to cache generation %s: %s", gen_id, e)

            logger.info(
                "Generation %s completed: queue=%.1fs, generation=%.1fs, total=%.1fs",
                gen_id, queue_latency, generation_latency, total_latency,
            )

    except Exception as e:
        logger.error("Music generation failed for %s: %s", gen_id, e)
        await db.update_music_generation_status(gen_id, "failed")


# --- History ---


@router.get("/music/history")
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


@router.patch("/music/history/{gen_id}")
async def update_history(gen_id: str, data: MusicHistoryUpdateRequest, db: Database = Depends(get_db)):
    gen = await db.get_music_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    await db.update_music_generation(
        gen_id,
        starred=data.starred,
        tags=data.tags,
    )
    return {"status": "ok"}


@router.delete("/music/history/{gen_id}")
async def delete_history(gen_id: str, db: Database = Depends(get_db)):
    gen = await db.get_music_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    if gen.audio_path:
        # Only unlink paths confined to the generations dir (fail safe).
        try:
            p = assert_within(GENERATIONS_DIR, Path(gen.audio_path))
        except ValueError:
            p = None
        if p and p.exists():
            p.unlink()
    await db.delete_music_generation(gen_id)
    return {"status": "ok"}


# --- Samples ---

_SAMPLES_DIR = Path(__file__).resolve().parent.parent.parent.parent / "samples"
_samples_lock = asyncio.Lock()
_ALLOWED_SAMPLE_EXTS = {".mp3", ".wav", ".flac", ".ogg", ".m4a"}
MAX_AUDIO_SIZE = 50 * 1024 * 1024


def _samples_manifest_path() -> Path:
    return _SAMPLES_DIR / "manifest.json"


def _load_samples_manifest() -> list[dict]:
    p = _samples_manifest_path()
    if p.exists():
        return json.loads(p.read_text())
    return []


def _save_samples_manifest(samples: list[dict]):
    _SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    _samples_manifest_path().write_text(json.dumps(samples, indent=2))


@router.get("/music/samples")
async def list_samples(limit: int = 50, offset: int = 0):
    return _load_samples_manifest()[offset:offset + limit]


@router.post("/music/samples")
async def upload_sample(name: str = Form(...), audio: UploadFile = File(...)):
    _SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    import uuid as _uuid
    sample_id = str(_uuid.uuid4())[:8]
    ext = (Path(audio.filename or "audio.mp3").suffix or ".mp3").lower()
    if ext not in _ALLOWED_SAMPLE_EXTS:
        raise HTTPException(400, f"Unsupported audio format '{ext}'. Allowed: {', '.join(sorted(_ALLOWED_SAMPLE_EXTS))}")
    filename = f"{sample_id}{ext}"
    dest = _SAMPLES_DIR / filename
    content = await audio.read(MAX_AUDIO_SIZE + 1)
    if len(content) > MAX_AUDIO_SIZE:
        raise HTTPException(413, f"Audio file exceeds {MAX_AUDIO_SIZE // (1024 * 1024)}MB limit")
    temp_dest = dest.with_suffix(dest.suffix + ".tmp")
    try:
        temp_dest.write_bytes(content)
        temp_dest.replace(dest)  # atomic rename
    except Exception:
        temp_dest.unlink(missing_ok=True)
        raise

    from datetime import datetime, timezone
    sample = {
        "id": sample_id,
        "name": name,
        "filename": filename,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    async with _samples_lock:
        manifest = _load_samples_manifest()
        manifest.append(sample)
        _save_samples_manifest(manifest)
    return {"status": "ok", "sample": sample}


@router.get("/music/samples/{sample_id}/audio")
async def get_sample_audio(sample_id: str):
    manifest = _load_samples_manifest()
    sample = next((s for s in manifest if s["id"] == sample_id), None)
    if not sample:
        raise HTTPException(404, "Sample not found")
    path = _SAMPLES_DIR / sample["filename"]
    if not path.exists():
        raise HTTPException(404, "Audio file not found")
    return FileResponse(str(path), media_type="audio/mpeg", filename=sample["filename"], content_disposition_type="inline")


@router.delete("/music/samples/{sample_id}")
async def delete_sample(sample_id: str):
    async with _samples_lock:
        manifest = _load_samples_manifest()
        sample = next((s for s in manifest if s["id"] == sample_id), None)
        if not sample:
            raise HTTPException(404, "Sample not found")
        path = _SAMPLES_DIR / sample["filename"]
        if path.exists():
            path.unlink()
        manifest = [s for s in manifest if s["id"] != sample_id]
        _save_samples_manifest(manifest)
    return {"status": "ok"}


# --- LLM Chat with Tools ---


@router.post("/music/chat")
async def music_chat(request: MusicChatRequest):
    """Stream LLM chat with web search/scrape tools for music assistance."""
    system = SYSTEM_PROMPT.replace("Always respond in English", f"Always respond in {request.language}")

    system_parts = [system]

    # Inject available LoRA style models
    lora_dir = _find_lora_dir()
    if lora_dir:
        available_loras = await list_loras()
        if available_loras:
            lora_info = "\n".join(
                f"- {l.name}: {l.display_name} — {l.description or 'Style model'}"
                f"{' (trigger: ' + l.trigger_words + ')' if l.trigger_words else ''}"
                for l in available_loras
            )
            system_parts.append(f"Available style models (LoRA adapters):\n{lora_info}\n\nYou can recommend these when the user's genre/style matches. Include lora_name and lora_strength in the config JSON when appropriate.")

    if request.selected_config:
        config_context = f"""Current selected config:
{json.dumps(request.selected_config.model_dump(), indent=2)}

The user is editing this config. Modify it based on their request and output an updated <<CONFIG>> block."""
        system_parts.append(config_context)

    messages = [{"role": "system", "content": "\n\n".join(system_parts)}]

    messages.extend(request.messages)

    tools = [
        {
            "type": "function",
            "function": {
                "name": "web_search",
                "description": "Search the web for song lyrics, artist information, music styles, or song details.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search query"}
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "web_scrape",
                "description": "Extract text content from a URL. Use this to get full lyrics from a lyrics page.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "URL to scrape"},
                        "selector": {"type": "string", "description": "Optional CSS selector to target specific content"}
                    },
                    "required": ["url"],
                },
            },
        },
    ]

    async def generate():
        llm_base = _get_llm_base()
        async with httpx.AsyncClient(timeout=300) as client:
            # First pass: stream from LLM, collect tool calls, yield content chunks
            req = client.build_request(
                "POST",
                f"{llm_base}/v1/chat/completions",
                json={
                    "model": _MODEL_NAME,
                    "messages": messages,
                    "tools": tools,
                    "stream": True,
                },
                timeout=300,
            )
            resp = await client.send(req, stream=True)

            tool_calls: dict[int, dict] = {}
            collected_content: list[str] = []
            buffer = ""

            async for chunk in resp.aiter_bytes():
                # Parse SSE lines from raw bytes
                text = chunk.decode(errors="replace")
                buffer += text
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.strip()
                    if not line or not line.startswith("data: "):
                        continue
                    payload = line[6:]
                    if payload == "[DONE]":
                        continue
                    try:
                        parsed = json.loads(payload)
                        delta = parsed.get("choices", [{}])[0].get("delta", {})
                        if delta.get("content"):
                            collected_content.append(delta["content"])
                        if delta.get("tool_calls"):
                            for tc in delta["tool_calls"]:
                                idx = tc.get("index", 0)
                                if idx not in tool_calls:
                                    tool_calls[idx] = {"id": "", "name": "", "arguments": ""}
                                if tc.get("id"):
                                    tool_calls[idx]["id"] = tc["id"]
                                if tc.get("function", {}).get("name"):
                                    tool_calls[idx]["name"] += tc["function"]["name"]
                                if tc.get("function", {}).get("arguments"):
                                    tool_calls[idx]["arguments"] += tc["function"]["arguments"]
                    except (json.JSONDecodeError, IndexError):
                        pass

                # If no tool calls so far, yield the raw chunk through to client
                if not tool_calls:
                    yield chunk

            await resp.aclose()

            # If tool calls were made, execute them and get final response
            if tool_calls:
                content_so_far = "".join(collected_content)
                assistant_msg = {"role": "assistant", "content": content_so_far or None}
                assistant_msg["tool_calls"] = [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": tc["arguments"],
                        },
                    }
                    for tc in tool_calls.values()
                ]
                messages.append(assistant_msg)

                for tc in tool_calls.values():
                    result = await _execute_tool(tc["name"], tc["arguments"])
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": result,
                    })

                # Second pass: stream the follow-up response directly
                resp2 = await client.send(
                    client.build_request(
                        "POST",
                        f"{llm_base}/v1/chat/completions",
                        json={
                            "model": _MODEL_NAME,
                            "messages": messages,
                            "stream": True,
                        },
                        timeout=300,
                    ),
                    stream=True,
                )
                async for chunk in resp2.aiter_bytes():
                    yield chunk
                await resp2.aclose()
            elif not collected_content:
                # No content and no tool calls — yield [DONE]
                yield b"data: [DONE]\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
    )


async def _execute_tool(name: str, arguments_json: str) -> str:
    try:
        args = json.loads(arguments_json)
    except json.JSONDecodeError:
        return "Error: invalid arguments"

    if name == "web_search":
        return await _tool_web_search(args.get("query", ""))
    elif name == "web_scrape":
        return await _tool_web_scrape(args.get("url", ""), args.get("selector"))
    return f"Unknown tool: {name}"


def _is_blocked_address(addr) -> bool:
    """Block any non-globally-routable resolved address.

    ipaddress.is_global covers loopback, private (RFC1918), link-local,
    reserved, and unspecified (0.0.0.0 / ::) ranges in one check — a superset of
    a hand-maintained deny list. IPv4-mapped IPv6 (e.g. ::ffff:127.0.0.1) is
    normalized to its IPv4 form first so it cannot smuggle a loopback target.
    """
    if addr.version == 6 and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return not addr.is_global


# Only plain web schemes/ports are permitted. The default port depends on the
# scheme; an explicit port that is not the scheme default is rejected.
_ALLOWED_SCHEME_PORTS = {"http": 80, "https": 443}


async def _resolve_url(url: str) -> tuple[bool, str | None, int | None]:
    """Check if a URL targets a private network and return the resolved IP/port.

    Returns (is_private, resolved_ip, port). If is_private is True, the URL
    should be blocked. ``port`` is the validated port to connect to.
    """
    import socket
    try:
        parsed = urlparse(url)
        scheme = (parsed.scheme or "").lower()
        if scheme not in _ALLOWED_SCHEME_PORTS:
            return True, None, None
        default_port = _ALLOWED_SCHEME_PORTS[scheme]
        # parsed.port may raise ValueError on a malformed port; it is accessed
        # inside this try/except so it fails closed.
        port = parsed.port if parsed.port is not None else default_port
        if port != default_port:
            # Reject any explicit port that is not the scheme's web default.
            return True, None, None
        hostname = parsed.hostname
        if not hostname:
            return True, None, None
        if hostname.lower() in ("localhost", "localhost.localdomain"):
            return True, None, None
        loop = asyncio.get_running_loop()
        resolved = await loop.run_in_executor(
            None,
            lambda: socket.getaddrinfo(hostname, port, proto=socket.IPPROTO_TCP),
        )
        for family, _type, _proto, _canon, sockaddr in resolved:
            addr = ipaddress.ip_address(sockaddr[0])
            if _is_blocked_address(addr):
                return True, None, None
            return False, str(addr), port
    except (socket.gaierror, ValueError, OSError):
        return True, None, None
    return True, None, None


async def _tool_web_search(query: str) -> str:
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        try:
            resp = await client.get(
                "https://html.duckduckgo.com/html/",
                params={"q": f"{query} lyrics"},
                headers={"User-Agent": "Mozilla/5.0 (compatible; Stack/1.0)"},
            )
            text = resp.text[:5000]
            clean = re.sub(r"<[^>]+>", " ", text)
            clean = re.sub(r"\s+", " ", clean).strip()
            return clean[:3000]
        except Exception as e:
            return f"Search failed: {e}"


async def _tool_web_scrape(url: str, selector: str | None = None) -> str:
    current_url = url
    # follow_redirects=False: every hop is re-validated through _resolve_url so a
    # public host cannot 30x-redirect us into an internal target (which would
    # bypass the private-IP / port allow-list checks).
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        try:
            for _ in range(5):
                is_private, resolved_ip, port = await _resolve_url(current_url)
                if is_private:
                    return "Error: URL targets a private/internal network"
                parsed = urlparse(current_url)
                hostname = parsed.hostname or ""
                # Bracket IPv6 literals for a well-formed Host header.
                host_header = f"[{hostname}]" if ":" in hostname else hostname
                # Connect to the validated, resolved IP to prevent DNS rebinding.
                ip_netloc = f"[{resolved_ip}]" if ":" in resolved_ip else resolved_ip
                safe_url = parsed._replace(netloc=f"{ip_netloc}:{port}").geturl()
                resp = await client.get(
                    safe_url,
                    headers={
                        "User-Agent": "Mozilla/5.0 (compatible; Stack/1.0)",
                        "Host": host_header,
                    },
                )
                if resp.status_code in (301, 302, 303, 307, 308) and "location" in resp.headers:
                    current_url = str(httpx.URL(current_url).join(resp.headers["location"]))
                    continue
                text = resp.text[:10000]
                clean = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL)
                clean = re.sub(r"<style[^>]*>.*?</style>", "", clean, flags=re.DOTALL)
                clean = re.sub(r"<[^>]+>", "\n", clean)
                clean = re.sub(r"\n\s*\n", "\n", clean)
                clean = re.sub(r"^\s+", "", clean, flags=re.MULTILINE)
                return clean.strip()[:5000]
            return "Error: too many redirects"
        except Exception as e:
            return f"Scrape failed: {e}"
