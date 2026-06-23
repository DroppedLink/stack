import asyncio
import json
import logging
import re
import uuid
from typing import Optional
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from stack.core.tts_normalizer import normalize_for_tts

# Hyphens between word characters cause F5-TTS to insert awkward pauses.
# e.g. "hub-and-spoke" → "hub and spoke", but em dashes " — " are left alone.
_INLINE_HYPHEN_RE = re.compile(r"(?<=\w)-(?=\w)")


def normalize_tts_text(text: str) -> str:
    """Normalize text for TTS synthesis (abbreviation/number expansion, hyphen removal, etc.)."""
    text = normalize_for_tts(text)
    return _INLINE_HYPHEN_RE.sub(" ", text)


# --- Pronunciation Dictionary Models ---


class PronunciationCreate(BaseModel):
    word: str
    replacement: str
    description: str = ""


class PronunciationUpdate(BaseModel):
    word: Optional[str] = None
    replacement: Optional[str] = None
    description: Optional[str] = None

from stack.config import StackConfig
from stack.core.arbiter import Arbiter
from stack.core.audio_utils import (
    load_audio as _load_audio,
    concat_audio as _concat_audio,
    generate_silence as _generate_silence,
    save_wav as _save_wav,
)
from stack.core.autostart import ensure_service_running
from stack.core.batch import create_job, get_job, run_job, job_to_zip
from stack.core.dialogue import parse_dialogue as _parse_dialogue, detect_speakers as _detect_speakers
from stack.core.markup import parse_markup
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.server.api.models import BatchRequest, MarkupSynthesizeRequest, DialogueRequest
from stack.server.api.services import _get_service_endpoint
from stack.server.api.voice_presets import _voices_dir, _load_preset_audio, _ambient_dir
from stack.server.dependencies import get_arbiter, get_config, get_db, get_supervisor

router = APIRouter()

MAX_TEXT_SIZE = 100_000

_background_tasks: set[asyncio.Task] = set()
_logger = logging.getLogger("stack.voice")


def _on_task_done(t: asyncio.Task):
    _background_tasks.discard(t)
    if not t.cancelled() and (exc := t.exception()):
        _logger.error("Background voice task failed: %s", exc)


def init_voice_batch(*args, **kwargs):  # back-compat no-op; deps come via Depends()
    pass


# --- Pronunciation Dictionary ---


@router.get("/voice/pronunciations")
async def list_pronunciations(limit: int = 50, offset: int = 0, db: Database = Depends(get_db)):
    return await db.list_pronunciations(limit=limit, offset=offset)


@router.post("/voice/pronunciations")
async def add_pronunciation(request: Request, db: Database = Depends(get_db)):
    # Accept both JSON and form data
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        body = await request.json()
        word = body.get("word")
        replacement = body.get("replacement")
        description = body.get("description", "")
    else:
        form = await request.form()
        word = form.get("word")
        replacement = form.get("replacement")
        description = form.get("description", "")

    if not word or not replacement:
        raise HTTPException(422, "Fields 'word' and 'replacement' are required")

    try:
        entry = await db.add_pronunciation(word, replacement, description)
    except Exception:
        raise HTTPException(409, f"Word '{word}' already exists in the dictionary")
    return {"status": "created", "entry": entry.model_dump()}


@router.patch("/voice/pronunciations/{entry_id}")
async def update_pronunciation(entry_id: str, request: Request, db: Database = Depends(get_db)):
    entry = await db.get_pronunciation(entry_id)
    if not entry:
        raise HTTPException(404, f"Entry '{entry_id}' not found")

    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        body = await request.json()
        word = body.get("word")
        replacement = body.get("replacement")
        description = body.get("description")
    else:
        form = await request.form()
        word = form.get("word")
        replacement = form.get("replacement")
        description = form.get("description")

    try:
        await db.update_pronunciation(entry_id, word=word, replacement=replacement, description=description)
    except Exception:
        raise HTTPException(409, f"Word '{word}' already exists in the dictionary")
    updated = await db.get_pronunciation(entry_id)
    return {"status": "updated", "entry": updated.model_dump()}


@router.delete("/voice/pronunciations/{entry_id}")
async def delete_pronunciation(entry_id: str, db: Database = Depends(get_db)):
    entry = await db.get_pronunciation(entry_id)
    if not entry:
        raise HTTPException(404, f"Entry '{entry_id}' not found")
    await db.delete_pronunciation(entry_id)
    return {"status": "deleted", "entry_id": entry_id}


# --- Batch Generation ---


@router.post("/voice/batch")
async def start_batch(
    req: BatchRequest,
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    # Auto-start F5-TTS if needed
    success, _was_running, err = await ensure_service_running(
        "f5-tts", supervisor, db, config, arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("f5-tts")
    if not endpoint:
        raise HTTPException(503, "F5-TTS service failed to start")

    if not req.texts:
        raise HTTPException(400, "No texts provided")

    job_id = str(uuid.uuid4())[:8]
    params = {
        "speed": req.speed, "cfg_strength": req.cfg_strength, "nfe_step": req.nfe_step,
        "sway_sampling_coef": req.sway_sampling_coef, "seed": req.seed,
        "remove_silence": req.remove_silence, "cross_fade_duration": req.cross_fade_duration,
    }
    create_job(job_id, req.texts, req.preset_id, params)

    task = asyncio.create_task(run_job(job_id, endpoint, _voices_dir()))
    _background_tasks.add(task)
    task.add_done_callback(_on_task_done)

    return {"job_id": job_id, "total": len(req.texts)}


@router.get("/voice/batch/{job_id}")
async def get_batch_status(job_id: str):
    job = get_job(job_id)
    if not job:
        raise HTTPException(404, f"Batch job '{job_id}' not found")
    return {
        "id": job["id"],
        "status": job["status"],
        "total": job["total"],
        "completed": job["completed"],
        "error": job["error"],
    }


@router.get("/voice/batch/{job_id}/download")
async def download_batch(job_id: str):
    job = get_job(job_id)
    if not job:
        raise HTTPException(404, f"Batch job '{job_id}' not found")
    if job["status"] != "completed":
        raise HTTPException(409, "Job not completed yet")

    zip_bytes = job_to_zip(job_id)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=batch_{job_id}.zip"},
    )


# --- Markup Synthesis ---


@router.post("/voice/synthesize/markup")
async def synthesize_markup(
    req: MarkupSynthesizeRequest,
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    # Auto-start F5-TTS if needed
    success, _was_running, err = await ensure_service_running(
        "f5-tts", supervisor, db, config, arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("f5-tts")
    if not endpoint:
        raise HTTPException(503, "F5-TTS service failed to start")

    if len(req.text) > MAX_TEXT_SIZE:
        raise HTTPException(413, f"Text exceeds {MAX_TEXT_SIZE:,} character limit")

    text = normalize_tts_text(await db.apply_pronunciations(req.text))
    segments = parse_markup(text)

    ref_text = req.ref_text
    ref_audio_bytes = None
    ref_audio_filename = "ref.wav"

    if req.preset_id:
        preset_data = _load_preset_audio(req.preset_id)
        if preset_data:
            ref_audio_bytes, ref_audio_filename, _preset_ref_text = preset_data
            ref_text = ref_text or _preset_ref_text

    audio_segments = []

    async with httpx.AsyncClient(timeout=120) as client:
        for seg in segments:
            if seg.silence_seconds > 0:
                silence = _generate_silence(seg.silence_seconds, 24000)
                audio_segments.append((silence, 24000))
                continue

            if not seg.text:
                continue

            data = {
                "text": seg.text,
                "ref_text": ref_text,
                "speed": str(seg.speed),
                "cfg_strength": str(seg.cfg_strength),
                "nfe_step": str(req.nfe_step),
                "sway_sampling_coef": str(req.sway_sampling_coef),
                "remove_silence": str(req.remove_silence).lower(),
                "seed": req.seed,
                "cross_fade_duration": str(req.cross_fade_duration),
            }
            files = {}
            if ref_audio_bytes:
                files["ref_audio"] = (ref_audio_filename, ref_audio_bytes, "audio/wav")

            resp = await client.post(
                f"{endpoint}/v1/audio/speech/upload",
                data=data,
                files=files if files else None,
            )
            if resp.status_code != 200:
                raise HTTPException(500, f"TTS error on segment '{seg.text[:50]}': {resp.text[:200]}")

            audio, sr = _load_audio(resp.content)
            audio_segments.append((audio, sr))

    if not audio_segments:
        raise HTTPException(400, "No audio segments generated")

    combined, sr = _concat_audio(audio_segments, crossfade_samples=480)
    wav_bytes = _save_wav(combined, sr)

    return Response(content=wav_bytes, media_type="audio/wav")


# --- Dialogue ---


@router.post("/voice/dialogue/preview")
async def preview_dialogue(req: DialogueRequest):
    lines = _parse_dialogue(req.script)
    if not lines:
        raise HTTPException(400, "No dialogue lines found. Use format: [Speaker]: text")
    speakers = _detect_speakers(lines)
    return {
        "speakers": speakers,
        "line_count": len(lines),
        "lines": [{"speaker": l.speaker, "text": l.text} for l in lines],
    }


@router.post("/voice/dialogue")
async def synthesize_dialogue(
    req: DialogueRequest,
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    # Auto-start F5-TTS if needed
    success, _was_running, err = await ensure_service_running(
        "f5-tts", supervisor, db, config, arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("f5-tts")
    if not endpoint:
        raise HTTPException(503, "F5-TTS service failed to start")

    lines = _parse_dialogue(req.script)
    if not lines:
        raise HTTPException(400, "No dialogue lines found. Use format: [Speaker]: text")

    preset_cache: dict[str, tuple[bytes, str, str]] = {}

    for preset_id in set(req.speaker_presets.values()):
        if preset_id in preset_cache:
            continue
        preset_data = _load_preset_audio(preset_id)
        if preset_data:
            preset_cache[preset_id] = preset_data

    audio_segments = []

    async with httpx.AsyncClient(timeout=120) as client:
        for line in lines:
            text = normalize_tts_text(await db.apply_pronunciations(line.text))
            preset_id = req.speaker_presets.get(line.speaker, "")
            ref_text = ""
            ref_audio_bytes = None
            ref_audio_filename = "ref.wav"

            if preset_id and preset_id in preset_cache:
                ref_audio_bytes, ref_audio_filename, ref_text = preset_cache[preset_id]

            data = {
                "text": text,
                "ref_text": ref_text,
                "speed": "1.0",
                "cfg_strength": "2.0",
                "nfe_step": str(req.nfe_step),
                "sway_sampling_coef": str(req.sway_sampling_coef),
                "remove_silence": str(req.remove_silence).lower(),
                "seed": req.seed,
                "cross_fade_duration": str(req.cross_fade_duration),
            }
            files = {}
            if ref_audio_bytes:
                files["ref_audio"] = (ref_audio_filename, ref_audio_bytes, "audio/wav")

            resp = await client.post(
                f"{endpoint}/v1/audio/speech/upload",
                data=data,
                files=files if files else None,
            )
            if resp.status_code != 200:
                raise HTTPException(500, f"TTS error for '{line.speaker}': {resp.text[:200]}")

            audio, sr = _load_audio(resp.content)
            audio_segments.append((audio, sr))
            audio_segments.append((_generate_silence(0.4, sr), sr))

    if not audio_segments:
        raise HTTPException(400, "No audio generated")

    combined, sr = _concat_audio(audio_segments, crossfade_samples=480)
    wav_bytes = _save_wav(combined, sr)

    return Response(content=wav_bytes, media_type="audio/wav")


# --- A/B Compare ---


@router.post("/voice/compare/{preset_id}")
async def compare_generate(
    preset_id: str, text: str = Form(...), speed: float = Form(default=1.0),
    cfg_strength: float = Form(default=1.0), nfe_step: int = Form(default=32),
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    # Auto-start F5-TTS if needed
    success, _was_running, err = await ensure_service_running(
        "f5-tts", supervisor, db, config, arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("f5-tts")
    if not endpoint:
        raise HTTPException(503, "F5-TTS service failed to start")

    preset_data = _load_preset_audio(preset_id)
    if not preset_data:
        raise HTTPException(404, f"Preset '{preset_id}' not found")

    preset_bytes, preset_filename, preset_ref_text = preset_data
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(
            f"{endpoint}/v1/audio/speech/upload",
            data={"text": text, "ref_text": preset_ref_text,
                  "speed": str(speed), "cfg_strength": str(cfg_strength), "nfe_step": str(nfe_step)},
            files={"ref_audio": (preset_filename, preset_bytes, "audio/wav")},
        )
    return Response(content=resp.content, media_type=resp.headers.get("content-type", "audio/wav"))


# --- Ambient Tracks ---


@router.get("/voice/ambient")
async def list_ambient_tracks(limit: int = 50, offset: int = 0, db: Database = Depends(get_db)):
    return await db.list_ambient_tracks(limit=limit, offset=offset)


@router.post("/voice/ambient")
async def upload_ambient_track(
    name: str = Form(...),
    category: str = Form(default=""),
    audio: UploadFile = File(...),
    db: Database = Depends(get_db),
):
    ambient_dir = _ambient_dir()
    ambient_dir.mkdir(parents=True, exist_ok=True)
    track_id = str(uuid.uuid4())[:8]
    suffix = Path(audio.filename or ".wav").suffix
    filename = f"{track_id}{suffix}"
    content = await audio.read()
    (ambient_dir / filename).write_bytes(content)

    duration = 0.0
    try:
        audio_data, sr = _load_audio(content)
        duration = round(len(audio_data) / sr, 2)
    except Exception:
        pass

    track = await db.add_ambient_track(
        name=name,
        file_path=str(ambient_dir / filename),
        category=category,
        duration_seconds=duration,
    )
    return {"status": "created", "track": track}


@router.delete("/voice/ambient/{track_id}")
async def delete_ambient_track(track_id: str, db: Database = Depends(get_db)):
    tracks = await db.list_ambient_tracks()
    track = next((t for t in tracks if t["id"] == track_id), None)
    if not track:
        raise HTTPException(404, f"Track '{track_id}' not found")
    p = Path(track["file_path"])
    if p.exists():
        p.unlink()
    await db.delete_ambient_track(track_id)
    return {"status": "deleted", "track_id": track_id}


# --- Mix ---


@router.post("/voice/mix")
async def mix_voice_with_ambient(
    voice_audio: UploadFile = File(...),
    ambient_track_id: str = Form(...),
    bg_volume: float = Form(default=0.3),
    ducking: bool = Form(default=True),
    db: Database = Depends(get_db),
):
    from stack.core.audio_utils import mix_audio as _mix

    tracks = await db.list_ambient_tracks()
    track = next((t for t in tracks if t["id"] == ambient_track_id), None)
    if not track:
        raise HTTPException(404, f"Track '{ambient_track_id}' not found")

    ambient_path = Path(track["file_path"])
    if not ambient_path.exists():
        raise HTTPException(404, "Ambient file not found")

    voice_bytes = await voice_audio.read()
    voice_arr, voice_sr = _load_audio(voice_bytes)
    bg_arr, bg_sr = _load_audio(str(ambient_path), target_sr=voice_sr)

    mixed = _mix(voice_arr, bg_arr, voice_vol=1.0, bg_vol=bg_volume, ducking=ducking)
    wav_bytes = _save_wav(mixed, voice_sr)

    return Response(content=wav_bytes, media_type="audio/wav")


# --- Streaming TTS ---


@router.post("/voice/synthesize/stream")
async def synthesize_stream(
    text: str = Form(...),
    ref_text: str = Form(default=""),
    speed: float = Form(default=1.0),
    cfg_strength: float = Form(default=1.0),
    nfe_step: int = Form(default=32),
    sway_sampling_coef: float = Form(default=-1.0),
    remove_silence: bool = Form(default=False),
    seed: str = Form(default=""),
    cross_fade_duration: float = Form(default=0.15),
    preset_id: str = Form(default=""),
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    # Auto-start F5-TTS if needed
    success, _was_running, err = await ensure_service_running(
        "f5-tts", supervisor, db, config, arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("f5-tts")
    if not endpoint:
        raise HTTPException(503, "F5-TTS service failed to start")

    if len(text) > MAX_TEXT_SIZE:
        raise HTTPException(413, f"Text exceeds {MAX_TEXT_SIZE:,} character limit")

    text = normalize_tts_text(await db.apply_pronunciations(text))

    ref_audio_bytes = None
    ref_audio_filename = "ref.wav"
    if preset_id:
        preset_data = _load_preset_audio(preset_id)
        if preset_data:
            ref_audio_bytes, ref_audio_filename, _preset_ref_text = preset_data
            ref_text = ref_text or _preset_ref_text

    async def generate_and_stream():
        async with httpx.AsyncClient(timeout=120) as client:
            data = {
                "text": text, "ref_text": ref_text, "speed": str(speed),
                "cfg_strength": str(cfg_strength), "nfe_step": str(nfe_step),
                "sway_sampling_coef": str(sway_sampling_coef),
                "remove_silence": str(remove_silence).lower(),
                "seed": seed, "cross_fade_duration": str(cross_fade_duration),
            }
            files = {}
            if ref_audio_bytes:
                files["ref_audio"] = (ref_audio_filename, ref_audio_bytes, "audio/wav")

            async with client.stream(
                "POST",
                f"{endpoint}/v1/audio/speech/stream",
                data=data,
                files=files if files else None,
            ) as resp:
                if resp.status_code != 200:
                    body = await resp.aread()
                    raise HTTPException(500, body.decode()[:200])
                async for chunk in resp.aiter_bytes(chunk_size=8192):
                    yield chunk

    return StreamingResponse(
        generate_and_stream(),
        media_type="audio/wav",
    )


# --- WebSocket Streaming TTS ---


@router.websocket("/ws/tts")
async def ws_tts_stream(
    ws: WebSocket,
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    await ws.accept()
    try:
        while True:
            msg = await ws.receive_json()
            text = msg.get("text", "").strip()
            if not text:
                await ws.send_json({"type": "error", "message": "No text provided"})
                continue

            if len(text) > MAX_TEXT_SIZE:
                await ws.send_json({"type": "error", "message": f"Text exceeds {MAX_TEXT_SIZE:,} character limit"})
                continue

            endpoint = _get_service_endpoint("f5-tts")
            if not endpoint:
                # Auto-start F5-TTS
                success, _was_running, err = await ensure_service_running(
                    "f5-tts", supervisor, db, config, arbiter,
                )
                if not success:
                    await ws.send_json({"type": "error", "message": f"TTS service unavailable: {err}"})
                    continue
                endpoint = _get_service_endpoint("f5-tts")
                if not endpoint:
                    await ws.send_json({"type": "error", "message": "TTS service failed to start"})
                    continue

            text = normalize_tts_text(await db.apply_pronunciations(text))
            preset_id = msg.get("preset_id", "")
            ref_text = msg.get("ref_text", "")
            ref_audio_bytes = None
            ref_audio_filename = "ref.wav"

            if preset_id:
                preset_data = _load_preset_audio(preset_id)
                if preset_data:
                    ref_audio_bytes, ref_audio_filename, _preset_ref_text = preset_data
                    ref_text = ref_text or _preset_ref_text

            data = {
                "text": text, "ref_text": ref_text,
                "speed": str(msg.get("speed", 1.0)),
                "cfg_strength": str(msg.get("cfg_strength", 2.0)),
                "nfe_step": str(msg.get("nfe_step", 32)),
                "sway_sampling_coef": str(msg.get("sway_sampling_coef", -1.0)),
                "remove_silence": str(msg.get("remove_silence", False)).lower(),
                "seed": str(msg.get("seed", "")),
                "cross_fade_duration": str(msg.get("cross_fade_duration", 0.15)),
            }
            files = {}
            if ref_audio_bytes:
                files["ref_audio"] = (ref_audio_filename, ref_audio_bytes, "audio/wav")

            try:
                async with httpx.AsyncClient(timeout=120) as client:
                    async with client.stream(
                        "POST",
                        f"{endpoint}/v1/audio/speech/stream",
                        data=data,
                        files=files if files else None,
                    ) as resp:
                        total = 0
                        async for chunk in resp.aiter_bytes(chunk_size=8192):
                            total += len(chunk)
                            await ws.send_bytes(chunk)
                        duration = resp.headers.get("X-Duration", "0")
                        await ws.send_json({"type": "done", "duration": float(duration), "bytes": total})
            except Exception as e:
                _logger.warning("WebSocket TTS stream error: %s", e)
                await ws.send_json({"type": "error", "message": str(e)})
    except WebSocketDisconnect:
        _logger.debug("WebSocket TTS client disconnected")
    except Exception:
        _logger.warning("WebSocket TTS unexpected error", exc_info=True)
    finally:
        try:
            await ws.close()
        except Exception:
            pass
