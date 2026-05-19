import asyncio
import base64
import json
import logging
import struct
import uuid
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException, UploadFile, File, Form, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response, StreamingResponse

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

router = APIRouter()

MAX_AUDIO_SIZE = 50 * 1024 * 1024
MAX_TEXT_SIZE = 100_000

_supervisor: Supervisor | None = None
_config: StackConfig | None = None
_db: Database | None = None
_arbiter: Arbiter | None = None

_logger = logging.getLogger("stack.voice")


def init_voice(supervisor: Supervisor, config: StackConfig, db: Database, arbiter: Arbiter):
    global _supervisor, _config, _db, _arbiter
    _supervisor = supervisor
    _config = config
    _db = db
    _arbiter = arbiter


def _voices_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent.parent / "voices"


def _load_manifest() -> dict:
    manifest_path = _voices_dir() / "manifest.json"
    if manifest_path.exists():
        return json.loads(manifest_path.read_text())
    return {"presets": []}


def _save_manifest(manifest: dict):
    manifest_path = _voices_dir() / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))


def _load_preset_audio(preset_id: str) -> tuple[bytes, str, str] | None:
    """Load preset audio bytes, filename, and ref_text.

    Returns (audio_bytes, filename, ref_text) or None if preset not found
    or audio file missing.
    """
    manifest = _load_manifest()
    preset = next((p for p in manifest.get("presets", []) if p["id"] == preset_id), None)
    if not preset:
        return None
    audio_path = _voices_dir() / preset["file"]
    if not audio_path.exists():
        return None
    return (audio_path.read_bytes(), preset["file"], preset.get("ref_text", ""))


def _ambient_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent.parent / "assets" / "ambient"


# --- STT ---


@router.post("/voice/transcribe")
async def transcribe_audio(
    file: UploadFile = File(...),
    language: str | None = Form(default=None),
):
    audio_bytes = await file.read()
    if len(audio_bytes) > MAX_AUDIO_SIZE:
        raise HTTPException(413, f"Audio file exceeds {MAX_AUDIO_SIZE // (1024 * 1024)}MB limit")

    # Auto-start Whisper STT if needed
    success, was_running, err = await ensure_service_running(
        "whisper-stt", _supervisor, _db, _config, _arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("whisper-stt")
    if not endpoint:
        raise HTTPException(503, "Whisper STT service failed to start")

    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(
            f"{endpoint}/v1/audio/transcriptions",
            files={"file": (file.filename, audio_bytes, file.content_type)},
            data={"language": language} if language else {},
        )
        result = resp.json()
        await _db.log_activity(
            "voice",
            "Speech transcription completed",
            description=f"Transcribed: {str(result.get('text', ''))[:80]}",
            service_id="whisper-stt",
            status="success",
            metadata={"language": language},
        )
        return result


# --- Voice Conversation Pipeline ---


_DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful assistant. Keep responses concise and conversational "
    "since they will be spoken aloud."
)


def _get_llm_endpoint() -> tuple[str, str]:
    """Look up LLM endpoint and model name dynamically.

    Returns (base_url, model_name). Always routes through the internal
    LLM proxy on port 8000, which provides thinking/fast mode routing
    and forwards to vLLM on port 8888. The proxy is started automatically
    by the vLLM runner for the qwen-122b service.
    """
    svc = next((s for s in _config.builtin_services if s.id == "qwen-122b"), None)
    model_name = svc.model_name if svc else "default"
    return "http://127.0.0.1:8000", model_name


@router.post("/voice/conversation")
async def voice_conversation(
    audio: UploadFile = File(...),
    voice: UploadFile | None = File(default=None),
    system_prompt: str = Form(default=_DEFAULT_SYSTEM_PROMPT),
    history: str = Form(default=""),
):
    """Voice-to-voice pipeline: audio in -> STT -> LLM -> TTS -> audio out.

    Accepts a multipart form with the user's spoken audio, an optional voice
    reference for TTS cloning, a system prompt, and conversation history.
    Returns the transcription, LLM text response, and synthesized audio as
    base64.
    """
    conversation_id = uuid.uuid4().hex[:12]
    start_time = asyncio.get_running_loop().time()

    # ── Step 1: STT ───────────────────────────────────────────────
    stt_ok, _, stt_err = await ensure_service_running(
        "whisper-stt", _supervisor, _db, _config, _arbiter,
    )
    if not stt_ok:
        raise HTTPException(503, f"STT service unavailable: {stt_err}")

    stt_endpoint = _get_service_endpoint("whisper-stt")
    if not stt_endpoint:
        raise HTTPException(503, "Whisper STT service failed to start")

    audio_bytes = await audio.read()
    if len(audio_bytes) > MAX_AUDIO_SIZE:
        raise HTTPException(413, f"Audio file exceeds {MAX_AUDIO_SIZE // (1024 * 1024)}MB limit")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0)) as client:
            stt_resp = await client.post(
                f"{stt_endpoint}/v1/audio/transcriptions",
                files={"file": (audio.filename or "audio.webm", audio_bytes, audio.content_type or "audio/webm")},
            )
            stt_resp.raise_for_status()
            stt_result = stt_resp.json()
    except httpx.TimeoutException:
        await _log_conversation(conversation_id, "stt_timeout", start_time)
        raise HTTPException(504, "Speech transcription timed out")
    except httpx.HTTPStatusError as exc:
        await _log_conversation(conversation_id, "stt_error", start_time, error=str(exc))
        raise HTTPException(502, f"STT service error: {exc.response.text[:200]}")
    except httpx.ConnectError:
        await _log_conversation(conversation_id, "stt_unavailable", start_time)
        raise HTTPException(502, "STT service connection refused")

    transcription = stt_result.get("text", "").strip()
    if not transcription:
        await _log_conversation(conversation_id, "stt_empty", start_time)
        raise HTTPException(400, "No speech detected in audio")

    _logger.info("Conversation %s: transcribed '%s'", conversation_id, transcription[:80])

    # ── Step 2: LLM ───────────────────────────────────────────────
    messages = []
    messages.append({"role": "system", "content": system_prompt})

    if history:
        try:
            history_messages = json.loads(history)
            if isinstance(history_messages, list):
                messages.extend(history_messages)
        except (json.JSONDecodeError, ValueError):
            pass  # ignore malformed history

    messages.append({"role": "user", "content": transcription})

    llm_base_url, llm_model = _get_llm_endpoint()
    llm_error = ""
    llm_text = ""

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
            llm_resp = await client.post(
                f"{llm_base_url}/v1/fast/chat/completions",
                json={
                    "model": llm_model,
                    "messages": messages,
                    "max_tokens": 500,
                    "stream": False,
                },
            )
            llm_resp.raise_for_status()
            llm_result = llm_resp.json()
    except httpx.TimeoutException:
        llm_error = "LLM response timed out"
        await _log_conversation(conversation_id, "llm_timeout", start_time, transcription=transcription, error=llm_error)
    except httpx.HTTPStatusError as exc:
        llm_error = f"LLM service error: {exc.response.text[:200]}"
        await _log_conversation(conversation_id, "llm_error", start_time, transcription=transcription, error=str(exc))
    except httpx.ConnectError:
        llm_error = "LLM proxy connection refused"
        await _log_conversation(conversation_id, "llm_unavailable", start_time, transcription=transcription, error=llm_error)
    except Exception as exc:
        llm_error = f"LLM failed: {exc}"
        await _log_conversation(conversation_id, "llm_error", start_time, transcription=transcription, error=str(exc))

    if not llm_error:
        choices = llm_result.get("choices", [])
        if not choices:
            llm_error = "LLM returned no response"
            await _log_conversation(conversation_id, "llm_no_response", start_time, transcription=transcription, error=llm_error)
        else:
            llm_text = (choices[0].get("message", {}).get("content") or "").strip()
            if not llm_text:
                llm_error = "LLM returned empty response"
                await _log_conversation(conversation_id, "llm_empty", start_time, transcription=transcription, error=llm_error)

    # Return partial result if LLM failed but STT succeeded
    if llm_error:
        elapsed = round((asyncio.get_running_loop().time() - start_time) * 1000, 1)
        _logger.warning("Conversation %s: LLM failed — '%s'", conversation_id, llm_error)
        return {
            "conversation_id": conversation_id,
            "transcription": transcription,
            "error": llm_error,
            "response": "",
            "audio_base64": "",
            "audio_format": "",
            "elapsed_ms": elapsed,
        }

    _logger.info("Conversation %s: LLM responded '%s'", conversation_id, llm_text[:80])

    # ── Step 3: TTS ───────────────────────────────────────────────
    tts_ok, _, tts_err = await ensure_service_running(
        "f5-tts", _supervisor, _db, _config, _arbiter,
    )
    if not tts_ok:
        await _log_conversation(conversation_id, "tts_unavailable", start_time, transcription=transcription, llm_text=llm_text)
        raise HTTPException(503, f"TTS service unavailable: {tts_err}")

    tts_endpoint = _get_service_endpoint("f5-tts")
    if not tts_endpoint:
        await _log_conversation(conversation_id, "tts_failed_start", start_time, transcription=transcription, llm_text=llm_text)
        raise HTTPException(503, "F5-TTS service failed to start")

    tts_text = await _db.apply_pronunciations(llm_text)

    voice_bytes = None
    voice_filename = "ref.wav"
    if voice:
        voice_bytes = await voice.read()
        if len(voice_bytes) > MAX_AUDIO_SIZE:
            raise HTTPException(413, f"Voice reference exceeds {MAX_AUDIO_SIZE // (1024 * 1024)}MB limit")
        voice_filename = voice.filename or "ref.wav"

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0)) as client:
            files = {}
            if voice_bytes:
                files["ref_audio"] = (voice_filename, voice_bytes, "audio/wav")
            data = {
                "text": tts_text,
                "ref_text": "",
                "speed": "1.0",
                "cfg_strength": "2.0",
                "nfe_step": "32",
                "sway_sampling_coef": "-1.0",
                "remove_silence": "true",
                "seed": "",
                "cross_fade_duration": "0.15",
            }
            tts_resp = await client.post(
                f"{tts_endpoint}/v1/audio/speech/upload",
                data=data,
                files=files if files else None,
            )
            tts_resp.raise_for_status()
    except httpx.TimeoutException:
        await _log_conversation(conversation_id, "tts_timeout", start_time, transcription=transcription, llm_text=llm_text)
        raise HTTPException(504, "Speech synthesis timed out")
    except httpx.HTTPStatusError as exc:
        await _log_conversation(conversation_id, "tts_error", start_time, transcription=transcription, llm_text=llm_text, error=str(exc))
        raise HTTPException(502, f"TTS service error: {exc.response.text[:200]}")
    except httpx.ConnectError:
        await _log_conversation(conversation_id, "tts_unavailable", start_time, transcription=transcription, llm_text=llm_text)
        raise HTTPException(502, "TTS service connection refused")

    audio_out = tts_resp.content
    content_type = tts_resp.headers.get("content-type", "audio/wav")
    audio_format = "wav"
    if "mp3" in content_type:
        audio_format = "mp3"
    elif "ogg" in content_type:
        audio_format = "ogg"

    audio_b64 = base64.b64encode(audio_out).decode("ascii")

    elapsed = round((asyncio.get_running_loop().time() - start_time) * 1000, 1)

    await _log_conversation(
        conversation_id, "success", start_time,
        transcription=transcription,
        llm_text=llm_text,
        audio_size=len(audio_out),
        total_ms=elapsed,
    )

    return {
        "conversation_id": conversation_id,
        "transcription": transcription,
        "response": llm_text,
        "audio_base64": audio_b64,
        "audio_format": audio_format,
        "elapsed_ms": elapsed,
    }


async def _log_conversation(
    conv_id: str,
    status: str,
    start_time: float,
    transcription: str = "",
    llm_text: str = "",
    audio_size: int = 0,
    total_ms: float = 0.0,
    error: str = "",
):
    """Log a voice conversation attempt to the activity feed."""
    try:
        elapsed = round((asyncio.get_running_loop().time() - start_time) * 1000, 1) if total_ms == 0.0 else total_ms
        description = f"[{conv_id}] "
        if status == "success":
            description += f"'{transcription[:50]}' -> '{llm_text[:50]}' ({audio_size} bytes, {elapsed}ms)"
        elif error:
            description += f"failed at {status}: {error[:100]}"
        else:
            description += f"failed at {status} ({elapsed}ms)"

        await _db.log_activity(
            "voice",
            "Voice conversation",
            description=description,
            service_id="voice-conversation",
            status="success" if status == "success" else "error",
            metadata={
                "conversation_id": conv_id,
                "step": status,
                "elapsed_ms": elapsed,
            },
        )
    except Exception:
        _logger.debug("Failed to log conversation activity", exc_info=True)


# --- TTS ---


@router.post("/voice/synthesize")
async def synthesize_speech(
    text: str = Form(...),
    ref_text: str = Form(default=""),
    speed: float = Form(default=1.0),
    cfg_strength: float = Form(default=1.0),
    nfe_step: int = Form(default=32),
    sway_sampling_coef: float = Form(default=-1.0),
    remove_silence: bool = Form(default=False),
    seed: str = Form(default=""),
    cross_fade_duration: float = Form(default=0.15),
    ref_audio: UploadFile | None = File(default=None),
    preset_id: str = Form(default=""),
):
    # Auto-start F5-TTS if needed
    success, _was_running, err = await ensure_service_running(
        "f5-tts", _supervisor, _db, _config, _arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("f5-tts")
    if not endpoint:
        raise HTTPException(503, "F5-TTS service failed to start")

    if len(text) > MAX_TEXT_SIZE:
        raise HTTPException(413, f"Text exceeds {MAX_TEXT_SIZE:,} character limit")

    text = await _db.apply_pronunciations(text)

    ref_audio_bytes_data = None
    ref_audio_filename = None
    if preset_id and not ref_audio:
        preset_data = _load_preset_audio(preset_id)
        if preset_data:
            _preset_bytes, _preset_filename, _preset_ref_text = preset_data
            if not ref_text:
                ref_text = _preset_ref_text
            ref_audio_bytes_data = _preset_bytes
            ref_audio_filename = _preset_filename

    if ref_audio:
        ref_audio_bytes_data = await ref_audio.read()
        ref_audio_filename = ref_audio.filename
        if len(ref_audio_bytes_data) > MAX_AUDIO_SIZE:
            raise HTTPException(413, f"Reference audio exceeds {MAX_AUDIO_SIZE // (1024 * 1024)}MB limit")

    async with httpx.AsyncClient(timeout=120) as client:
        files = {}
        if ref_audio_bytes_data:
            files["ref_audio"] = (ref_audio_filename, ref_audio_bytes_data, ref_audio.content_type if ref_audio else "audio/wav")
        data = {
            "text": text, "ref_text": ref_text, "speed": str(speed),
            "cfg_strength": str(cfg_strength), "nfe_step": str(nfe_step),
            "sway_sampling_coef": str(sway_sampling_coef),
            "remove_silence": str(remove_silence).lower(),
            "seed": seed,
            "cross_fade_duration": str(cross_fade_duration),
        }
        resp = await client.post(
            f"{endpoint}/v1/audio/speech/upload",
            data=data,
            files=files if files else None,
        )

    content_type = resp.headers.get("content-type", "audio/wav")
    audio_bytes = resp.content
    gen_id = str(uuid.uuid4())[:8]
    gens_dir = Path(__file__).resolve().parent.parent.parent.parent / "generations"
    gens_dir.mkdir(exist_ok=True)
    audio_filename = f"{gen_id}.wav"
    (gens_dir / audio_filename).write_bytes(audio_bytes)

    duration = 0.0
    if len(audio_bytes) > 44:
        data_size = struct.unpack_from("<I", audio_bytes, 40)[0]
        sample_rate = struct.unpack_from("<I", audio_bytes, 24)[0]
        channels = struct.unpack_from("<H", audio_bytes, 22)[0]
        bits = struct.unpack_from("<H", audio_bytes, 34)[0]
        if sample_rate and channels and bits:
            duration = data_size / (sample_rate * channels * (bits // 8))

    await _db.save_generation(
        text=text,
        audio_path=str(gens_dir / audio_filename),
        duration_seconds=round(duration, 2),
        preset_id=preset_id or None,
        ref_text=ref_text,
        params={
            "speed": speed, "cfg_strength": cfg_strength, "nfe_step": nfe_step,
            "sway_sampling_coef": sway_sampling_coef, "seed": seed,
            "remove_silence": remove_silence,
        },
    )

    await _db.log_activity(
        "voice",
        "Voice synthesis completed",
        description=f"Text: {text[:80]}{'...' if len(text) > 80 else ''} ({round(duration, 1)}s)",
        service_id="f5-tts",
        status="success",
        metadata={"duration": round(duration, 2), "preset_id": preset_id or None},
    )

    return Response(content=audio_bytes, media_type=content_type, headers={"X-Generation-Id": gen_id})


# --- Voice Presets ---


@router.get("/voice/presets")
async def list_voice_presets(q: str = "", emotion: str = "", tag: str = ""):
    manifest = _load_manifest()
    presets = manifest["presets"]
    if q:
        ql = q.lower()
        presets = [p for p in presets if ql in p.get("name", "").lower() or ql in p.get("description", "").lower()]
    if emotion:
        presets = [p for p in presets if emotion.lower() in [e.lower() for e in p.get("emotions", [])]]
    if tag:
        presets = [p for p in presets if tag.lower() in [t.lower() for t in p.get("tags", [])]]
    return presets


@router.get("/voice/presets/{preset_id}/audio")
async def get_preset_audio(preset_id: str):
    manifest = _load_manifest()
    preset = next((p for p in manifest["presets"] if p["id"] == preset_id), None)
    if not preset:
        raise HTTPException(404, f"Preset '{preset_id}' not found")
    path = _voices_dir() / preset["file"]
    if not path.exists():
        raise HTTPException(404, f"Preset audio file not found")
    return FileResponse(path, media_type="audio/wav", filename=preset["file"], content_disposition_type="inline")


@router.post("/voice/presets")
async def create_voice_preset(
    name: str = Form(...),
    description: str = Form(default=""),
    gender: str = Form(default="unknown"),
    accent: str = Form(default=""),
    ref_text: str = Form(default=""),
    audio: UploadFile = File(...),
):
    voices_dir = _voices_dir()
    voices_dir.mkdir(exist_ok=True)

    preset_id = name.lower().replace(" ", "_").replace("-", "_")
    manifest = _load_manifest()
    existing_ids = {p["id"] for p in manifest["presets"]}
    base_id = preset_id
    counter = 1
    while preset_id in existing_ids:
        preset_id = f"{base_id}_{counter}"
        counter += 1

    filename = f"preset_{preset_id}.wav"
    content = await audio.read()
    (voices_dir / filename).write_bytes(content)

    preset = {
        "id": preset_id,
        "name": name,
        "description": description,
        "gender": gender,
        "accent": accent,
        "ref_text": ref_text,
        "file": filename,
    }
    manifest["presets"].append(preset)
    _save_manifest(manifest)

    return {"status": "created", "preset": preset}


@router.delete("/voice/presets/{preset_id}")
async def delete_voice_preset(preset_id: str):
    manifest = _load_manifest()
    preset = next((p for p in manifest["presets"] if p["id"] == preset_id), None)
    if not preset:
        raise HTTPException(404, f"Preset '{preset_id}' not found")

    path = _voices_dir() / preset["file"]
    if path.exists():
        path.unlink()

    manifest["presets"] = [p for p in manifest["presets"] if p["id"] != preset_id]
    _save_manifest(manifest)
    return {"status": "deleted", "preset_id": preset_id}


@router.patch("/voice/presets/{preset_id}")
async def update_voice_preset(
    preset_id: str,
    name: str | None = Form(default=None),
    description: str | None = Form(default=None),
    gender: str | None = Form(default=None),
    accent: str | None = Form(default=None),
    ref_text: str | None = Form(default=None),
    audio: UploadFile | None = File(default=None),
):
    manifest = _load_manifest()
    preset = next((p for p in manifest["presets"] if p["id"] == preset_id), None)
    if not preset:
        raise HTTPException(404, f"Preset '{preset_id}' not found")

    if name is not None:
        preset["name"] = name
    if description is not None:
        preset["description"] = description
    if gender is not None:
        preset["gender"] = gender
    if accent is not None:
        preset["accent"] = accent
    if ref_text is not None:
        preset["ref_text"] = ref_text

    if audio:
        voices_dir = _voices_dir()
        content = await audio.read()
        (voices_dir / preset["file"]).write_bytes(content)

    _save_manifest(manifest)
    return {"status": "updated", "preset": preset}


# --- Generation History ---


@router.get("/voice/history")
async def list_history(starred: bool = False):
    return await _db.list_generations(starred_only=starred)


@router.get("/voice/history/{gen_id}/audio")
async def get_history_audio(gen_id: str):
    record = await _db.get_generation(gen_id)
    if not record:
        raise HTTPException(404, f"Generation '{gen_id}' not found")
    if not record.audio_path or not Path(record.audio_path).exists():
        raise HTTPException(404, "Audio file not found")
    return FileResponse(record.audio_path, media_type="audio/wav", filename=f"{gen_id}.wav", content_disposition_type="inline")


@router.patch("/voice/history/{gen_id}")
async def update_history(gen_id: str, starred: bool | None = None, tags: str | None = None):
    record = await _db.get_generation(gen_id)
    if not record:
        raise HTTPException(404, f"Generation '{gen_id}' not found")
    await _db.update_generation(
        gen_id,
        starred=starred,
        tags=json.loads(tags) if tags else None,
    )
    return {"status": "updated", "gen_id": gen_id}


@router.delete("/voice/history/{gen_id}")
async def delete_history(gen_id: str):
    record = await _db.get_generation(gen_id)
    if not record:
        raise HTTPException(404, f"Generation '{gen_id}' not found")
    if record.audio_path and Path(record.audio_path).exists():
        Path(record.audio_path).unlink()
    await _db.delete_generation(gen_id)
    return {"status": "deleted", "gen_id": gen_id}


@router.post("/voice/history/{gen_id}/regenerate")
async def regenerate_from_history(gen_id: str):
    record = await _db.get_generation(gen_id)
    if not record:
        raise HTTPException(404, f"Generation '{gen_id}' not found")

    endpoint = _get_service_endpoint("f5-tts")
    if not endpoint:
        # Auto-start F5-TTS if needed
        success, _was_running, err = await ensure_service_running(
            "f5-tts", _supervisor, _db, _config, _arbiter,
        )
        if not success:
            raise HTTPException(503, err)
        endpoint = _get_service_endpoint("f5-tts")
        if not endpoint:
            raise HTTPException(503, "F5-TTS service failed to start")

    text = await _db.apply_pronunciations(record.text)
    params = record.params

    async with httpx.AsyncClient(timeout=120) as client:
        data = {
            "text": text, "ref_text": record.ref_text,
            "speed": str(params.get("speed", 1.0)),
            "cfg_strength": str(params.get("cfg_strength", 2.0)),
            "nfe_step": str(params.get("nfe_step", 32)),
            "sway_sampling_coef": str(params.get("sway_sampling_coef", -1.0)),
            "remove_silence": str(params.get("remove_silence", False)).lower(),
            "seed": str(params.get("seed", "")),
        }
        resp = await client.post(
            f"{endpoint}/v1/audio/speech/upload",
            data=data,
        )

    content_type = resp.headers.get("content-type", "audio/wav")
    audio_bytes = resp.content
    new_id = str(uuid.uuid4())[:8]
    gens_dir = Path(__file__).resolve().parent.parent.parent.parent / "generations"
    gens_dir.mkdir(exist_ok=True)
    (gens_dir / f"{new_id}.wav").write_bytes(audio_bytes)

    new_record = await _db.save_generation(
        text=text,
        audio_path=str(gens_dir / f"{new_id}.wav"),
        preset_id=record.preset_id,
        ref_text=record.ref_text,
        params=params,
        tags=record.tags,
    )
    return {"status": "regenerated", "generation": new_record.model_dump()}


# --- Pronunciation Dictionary ---


@router.get("/voice/pronunciations")
async def list_pronunciations():
    return await _db.list_pronunciations()


@router.post("/voice/pronunciations")
async def add_pronunciation(
    word: str = Form(...),
    replacement: str = Form(...),
    description: str = Form(default=""),
):
    try:
        entry = await _db.add_pronunciation(word, replacement, description)
    except Exception:
        raise HTTPException(409, f"Word '{word}' already exists in the dictionary")
    return {"status": "created", "entry": entry.model_dump()}


@router.patch("/voice/pronunciations/{entry_id}")
async def update_pronunciation(
    entry_id: str,
    word: str | None = Form(default=None),
    replacement: str | None = Form(default=None),
    description: str | None = Form(default=None),
):
    entry = await _db.get_pronunciation(entry_id)
    if not entry:
        raise HTTPException(404, f"Entry '{entry_id}' not found")
    try:
        await _db.update_pronunciation(entry_id, word=word, replacement=replacement, description=description)
    except Exception:
        raise HTTPException(409, f"Word '{word}' already exists in the dictionary")
    updated = await _db.get_pronunciation(entry_id)
    return {"status": "updated", "entry": updated.model_dump()}


@router.delete("/voice/pronunciations/{entry_id}")
async def delete_pronunciation(entry_id: str):
    entry = await _db.get_pronunciation(entry_id)
    if not entry:
        raise HTTPException(404, f"Entry '{entry_id}' not found")
    await _db.delete_pronunciation(entry_id)
    return {"status": "deleted", "entry_id": entry_id}


# --- Batch Generation ---


@router.post("/voice/batch")
async def start_batch(req: BatchRequest):
    # Auto-start F5-TTS if needed
    success, _was_running, err = await ensure_service_running(
        "f5-tts", _supervisor, _db, _config, _arbiter,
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

    asyncio.create_task(run_job(job_id, endpoint, _voices_dir()))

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
async def synthesize_markup(req: MarkupSynthesizeRequest):
    # Auto-start F5-TTS if needed
    success, _was_running, err = await ensure_service_running(
        "f5-tts", _supervisor, _db, _config, _arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("f5-tts")
    if not endpoint:
        raise HTTPException(503, "F5-TTS service failed to start")

    if len(req.text) > MAX_TEXT_SIZE:
        raise HTTPException(413, f"Text exceeds {MAX_TEXT_SIZE:,} character limit")

    text = await _db.apply_pronunciations(req.text)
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
async def synthesize_dialogue(req: DialogueRequest):
    # Auto-start F5-TTS if needed
    success, _was_running, err = await ensure_service_running(
        "f5-tts", _supervisor, _db, _config, _arbiter,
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
            text = await _db.apply_pronunciations(line.text)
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
async def compare_generate(preset_id: str, text: str = Form(...), speed: float = Form(default=1.0), cfg_strength: float = Form(default=1.0), nfe_step: int = Form(default=32)):
    # Auto-start F5-TTS if needed
    success, _was_running, err = await ensure_service_running(
        "f5-tts", _supervisor, _db, _config, _arbiter,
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
async def list_ambient_tracks():
    return await _db.list_ambient_tracks()


@router.post("/voice/ambient")
async def upload_ambient_track(
    name: str = Form(...),
    category: str = Form(default=""),
    audio: UploadFile = File(...),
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

    track = await _db.add_ambient_track(
        name=name,
        file_path=str(ambient_dir / filename),
        category=category,
        duration_seconds=duration,
    )
    return {"status": "created", "track": track}


@router.delete("/voice/ambient/{track_id}")
async def delete_ambient_track(track_id: str):
    tracks = await _db.list_ambient_tracks()
    track = next((t for t in tracks if t["id"] == track_id), None)
    if not track:
        raise HTTPException(404, f"Track '{track_id}' not found")
    p = Path(track["file_path"])
    if p.exists():
        p.unlink()
    await _db.delete_ambient_track(track_id)
    return {"status": "deleted", "track_id": track_id}


@router.post("/voice/mix")
async def mix_voice_with_ambient(
    voice_audio: UploadFile = File(...),
    ambient_track_id: str = Form(...),
    bg_volume: float = Form(default=0.3),
    ducking: bool = Form(default=True),
):
    from stack.core.audio_utils import mix_audio as _mix

    tracks = await _db.list_ambient_tracks()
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
):
    # Auto-start F5-TTS if needed
    success, _was_running, err = await ensure_service_running(
        "f5-tts", _supervisor, _db, _config, _arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("f5-tts")
    if not endpoint:
        raise HTTPException(503, "F5-TTS service failed to start")

    if len(text) > MAX_TEXT_SIZE:
        raise HTTPException(413, f"Text exceeds {MAX_TEXT_SIZE:,} character limit")

    text = await _db.apply_pronunciations(text)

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
async def ws_tts_stream(ws: WebSocket):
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
                    "f5-tts", _supervisor, _db, _config, _arbiter,
                )
                if not success:
                    await ws.send_json({"type": "error", "message": f"TTS service unavailable: {err}"})
                    continue
                endpoint = _get_service_endpoint("f5-tts")
                if not endpoint:
                    await ws.send_json({"type": "error", "message": "TTS service failed to start"})
                    continue

            text = await _db.apply_pronunciations(text)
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
