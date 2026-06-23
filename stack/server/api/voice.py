import asyncio
import base64
import json
import logging
import subprocess
import struct
import time
import uuid
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import Response

from stack.config import StackConfig
from stack.core.arbiter import Arbiter
from stack.core.autostart import ensure_service_running
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.server.api.services import _get_service_endpoint
from stack.server.api.voice_presets import _voices_dir, _load_preset_audio
from stack.core.tts_cache import tts_cache
from stack.server.dependencies import (
    _get_config,
    _get_db,
    get_arbiter,
    get_config,
    get_db,
    get_supervisor,
)

# Re-export for backward compatibility (voice_api.py imports these)
from stack.server.api.voice_batch import MAX_TEXT_SIZE  # noqa: F401

MAX_AUDIO_SIZE = 50 * 1024 * 1024

# Re-export normalize_tts_text so voice_api.py can import it without circular deps
from stack.server.api.voice_batch import normalize_tts_text  # noqa: F401, E402


router = APIRouter()

_logger = logging.getLogger("stack.voice")


def init_voice(*args, **kwargs):  # back-compat no-op; deps come via Depends()
    pass


# --- STT ---


@router.post("/voice/transcribe")
async def transcribe_audio(
    file: UploadFile = File(...),
    language: str | None = Form(default=None),
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    audio_bytes = await file.read()
    if len(audio_bytes) > MAX_AUDIO_SIZE:
        raise HTTPException(413, f"Audio file exceeds {MAX_AUDIO_SIZE // (1024 * 1024)}MB limit")

    # Auto-start Whisper STT if needed
    success, was_running, err = await ensure_service_running(
        "whisper-stt", supervisor, db, config, arbiter,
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
        await db.log_activity(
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
    config = _get_config()
    svc = next((s for s in config.builtin_services if s.id == "qwen-122b"), None) if config else None
    model_name = svc.model_name if svc else "default"
    return "http://127.0.0.1:8000", model_name


@router.post("/voice/conversation")
async def voice_conversation(
    audio: UploadFile = File(...),
    voice: UploadFile | None = File(default=None),
    system_prompt: str = Form(default=_DEFAULT_SYSTEM_PROMPT),
    history: str = Form(default=""),
    language: str = Form(default="en"),
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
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
        "whisper-stt", supervisor, db, config, arbiter,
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
                data={"language": language},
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
        "f5-tts", supervisor, db, config, arbiter,
    )
    if not tts_ok:
        await _log_conversation(conversation_id, "tts_unavailable", start_time, transcription=transcription, llm_text=llm_text)
        raise HTTPException(503, f"TTS service unavailable: {tts_err}")

    tts_endpoint = _get_service_endpoint("f5-tts")
    if not tts_endpoint:
        await _log_conversation(conversation_id, "tts_failed_start", start_time, transcription=transcription, llm_text=llm_text)
        raise HTTPException(503, "F5-TTS service failed to start")

    tts_text = normalize_tts_text(await db.apply_pronunciations(llm_text))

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
    db = _get_db()
    if db is None:
        return
    try:
        elapsed = round((asyncio.get_running_loop().time() - start_time) * 1000, 1) if total_ms == 0.0 else total_ms
        description = f"[{conv_id}] "
        if status == "success":
            description += f"'{transcription[:50]}' -> '{llm_text[:50]}' ({audio_size} bytes, {elapsed}ms)"
        elif error:
            description += f"failed at {status}: {error[:100]}"
        else:
            description += f"failed at {status} ({elapsed}ms)"

        await db.log_activity(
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
    output_format: str = Form(default="wav"),
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    # Check cache first
    cached = tts_cache.get(text, ref_text, speed, cfg_strength, nfe_step, preset_id, output_format)
    if cached:
        _logger.info("SYNTHESIZE CACHE HIT text=%r", text[:80])
        return Response(content=cached[0], media_type=cached[1], headers={"X-Generation-Id": "cached"})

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

    t0 = time.monotonic()

    _logger.info("SYNTHESIZE text=%r ref_text=%r speed=%.1f cfg=%.1f nfe=%d preset=%s ref_audio=%s",
                 text[:100], ref_text[:100] if ref_text else "", speed, cfg_strength, nfe_step,
                 preset_id, ref_audio.filename if ref_audio else None)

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
        ref_audio_bytes_data = await ref_audio.read(MAX_AUDIO_SIZE + 1)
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

    await db.save_generation(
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

    await db.log_activity(
        "voice",
        "Voice synthesis completed",
        description=f"Text: {text[:80]}{'...' if len(text) > 80 else ''} ({round(duration, 1)}s)",
        service_id="f5-tts",
        status="success",
        metadata={"duration": round(duration, 2), "preset_id": preset_id or None},
    )

    # Audio format conversion (wav → mp3/ogg)
    format_map = {"wav": "audio/wav", "mp3": "audio/mpeg", "ogg": "audio/ogg"}
    if output_format not in format_map:
        raise HTTPException(422, f"Unsupported format '{output_format}'. Use: wav, mp3, ogg")

    if output_format != "wav":
        try:
            proc = subprocess.run(
                ["ffmpeg", "-y", "-i", "pipe:0", "-f", output_format,
                 "-codec:a", "libmp3lame" if output_format == "mp3" else "libvorbis",
                 "-q:a", "4" if output_format == "mp3" else "",
                 "pipe:1"],
                input=audio_bytes,
                capture_output=True,
                timeout=15,
            )
            if proc.returncode != 0:
                _logger.warning("ffmpeg conversion failed: %s", proc.stderr.decode()[:200])
            else:
                audio_bytes = proc.stdout
                content_type = format_map[output_format]
        except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
            _logger.warning("Audio conversion failed, returning WAV: %s", exc)

    elapsed = round((time.monotonic() - t0) * 1000)
    _logger.info("SYNTHESIZE text=%r elapsed=%dms", text[:100], elapsed)

    # Cache only raw WAV — converted formats add variable overhead
    if output_format == "wav":
        tts_cache.put(text, ref_text, speed, cfg_strength, nfe_step, preset_id, output_format, audio_bytes, content_type)

    return Response(content=audio_bytes, media_type=content_type, headers={"X-Generation-Id": gen_id})
