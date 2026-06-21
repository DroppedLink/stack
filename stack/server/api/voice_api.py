import json
import logging
import subprocess

import httpx
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

_logger = logging.getLogger("stack.voice_api")

from stack.config import StackConfig
from stack.server.api.voice import MAX_AUDIO_SIZE, MAX_TEXT_SIZE, normalize_tts_text
from stack.core.arbiter import Arbiter
from stack.core.autostart import ensure_service_running
from stack.core.paths import safe_join
from stack.server.api.auth import require_api_key

router = APIRouter(prefix="/api/v1/voice/external", dependencies=[Depends(require_api_key)])


class SynthesizeRequest(BaseModel):
    text: str
    preset_id: str = ""
    speed: float = 1.0
    cfg_strength: float = 2.0
    nfe_step: int = 32
    sway_sampling_coef: float = -1.0
    remove_silence: bool = False
    seed: str = ""
    output_format: str = "wav"


# These are set by init_voice_api
_supervisor = None
_db = None
_voices_dir = None
_config = None
_arbiter = None


def init_voice_api(supervisor, db, voices_dir, config=None, arbiter=None):
    global _supervisor, _db, _voices_dir, _config, _arbiter
    _supervisor = supervisor
    _db = db
    _voices_dir = voices_dir
    _config = config
    _arbiter = arbiter


def _get_service_endpoint(service_id: str) -> str | None:
    info = _supervisor.get_info(service_id)
    if info and info.process.returncode is None:
        return f"http://localhost:{info.port}"
    return None


@router.get("/health")
async def health_check():
    stt_endpoint = _get_service_endpoint("whisper-stt")
    tts_endpoint = _get_service_endpoint("f5-tts")
    result = {
        "stt": "running" if stt_endpoint else "down",
        "tts": "running" if tts_endpoint else "down",
    }
    if tts_endpoint:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(f"{tts_endpoint}/health")
                if resp.status_code == 200:
                    tts_health = resp.json()
                    result["tts_model_loaded"] = tts_health.get("model_loaded", False)
        except Exception:
            pass
    return result


@router.get("/presets")
async def list_presets():
    manifest_path = _voices_dir / "manifest.json"
    if not manifest_path.exists():
        return []
    manifest = json.loads(manifest_path.read_text())
    return [
        {"id": p["id"], "name": p["name"], "description": p["description"], "gender": p.get("gender", ""), "accent": p.get("accent", "")}
        for p in manifest.get("presets", [])
    ]


@router.post("/synthesize")
async def external_synthesize(req: SynthesizeRequest):
    # Auto-start F5-TTS if needed
    if _config and _arbiter:
        success, _was_running, err = await ensure_service_running(
            "f5-tts", _supervisor, _db, _config, _arbiter,
        )
        if not success:
            raise HTTPException(503, err)

    endpoint = _get_service_endpoint("f5-tts")
    if not endpoint:
        raise HTTPException(409, "F5-TTS service is not running")

    if len(req.text) > MAX_TEXT_SIZE:
        raise HTTPException(413, f"Text exceeds {MAX_TEXT_SIZE:,} character limit")

    # Apply pronunciation dictionary and text normalization
    text = normalize_tts_text(await _db.apply_pronunciations(req.text))

    # Resolve preset if specified
    ref_text = ""
    ref_audio_bytes = None
    ref_audio_filename = "ref.wav"

    if req.preset_id:
        manifest_path = _voices_dir / "manifest.json"
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text())
            preset = next((p for p in manifest.get("presets", []) if p["id"] == req.preset_id), None)
            if not preset:
                raise HTTPException(404, f"Preset '{req.preset_id}' not found")
            ref_text = preset.get("ref_text", "")
            try:
                audio_path = safe_join(_voices_dir, preset["file"])
            except ValueError:
                raise HTTPException(400, "Invalid preset audio path")
            if audio_path.exists():
                ref_audio_bytes = audio_path.read_bytes()
                ref_audio_filename = audio_path.name

    data = {
        "text": text,
        "ref_text": ref_text,
        "speed": str(req.speed),
        "cfg_strength": str(req.cfg_strength),
        "nfe_step": str(req.nfe_step),
        "sway_sampling_coef": str(req.sway_sampling_coef),
        "remove_silence": str(req.remove_silence).lower(),
        "seed": req.seed,
    }

    async with httpx.AsyncClient(timeout=120) as client:
        files = {}
        if ref_audio_bytes:
            files["ref_audio"] = (ref_audio_filename, ref_audio_bytes, "audio/wav")
        resp = await client.post(
            f"{endpoint}/v1/audio/speech/upload",
            data=data,
            files=files if files else None,
        )

    if resp.status_code != 200:
        raise HTTPException(500, f"TTS service error: {resp.text[:200]}")

    audio_bytes = resp.content
    content_type = resp.headers.get("content-type", "audio/wav")

    # Audio format conversion (wav → mp3/ogg)
    format_map = {"wav": "audio/wav", "mp3": "audio/mpeg", "ogg": "audio/ogg"}
    if req.output_format not in format_map:
        raise HTTPException(422, f"Unsupported format '{req.output_format}'. Use: wav, mp3, ogg")

    if req.output_format != "wav":
        try:
            proc = subprocess.run(
                ["ffmpeg", "-y", "-i", "pipe:0", "-f", req.output_format,
                 "-codec:a", "libmp3lame" if req.output_format == "mp3" else "libvorbis",
                 "-q:a", "4" if req.output_format == "mp3" else "",
                 "pipe:1"],
                input=audio_bytes,
                capture_output=True,
                timeout=15,
            )
            if proc.returncode != 0:
                _logger.warning("ffmpeg conversion failed: %s", proc.stderr.decode()[:200])
            else:
                audio_bytes = proc.stdout
                content_type = format_map[req.output_format]
        except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
            _logger.warning("Audio conversion failed, returning WAV: %s", exc)

    return Response(
        content=audio_bytes,
        media_type=content_type,
    )


@router.post("/synthesize/stream")
async def external_synthesize_stream(req: SynthesizeRequest):
    """Streaming TTS synthesis — returns chunked WAV for real-time playback."""
    # Auto-start F5-TTS if needed
    if _config and _arbiter:
        success, _was_running, err = await ensure_service_running(
            "f5-tts", _supervisor, _db, _config, _arbiter,
        )
        if not success:
            raise HTTPException(503, err)

    endpoint = _get_service_endpoint("f5-tts")
    if not endpoint:
        raise HTTPException(409, "F5-TTS service is not running")

    if len(req.text) > MAX_TEXT_SIZE:
        raise HTTPException(413, f"Text exceeds {MAX_TEXT_SIZE:,} character limit")

    text = normalize_tts_text(await _db.apply_pronunciations(req.text))

    # Resolve preset if specified
    ref_text = ""
    ref_audio_bytes = None
    ref_audio_filename = "ref.wav"

    if req.preset_id:
        manifest_path = _voices_dir / "manifest.json"
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text())
            preset = next((p for p in manifest.get("presets", []) if p["id"] == req.preset_id), None)
            if not preset:
                raise HTTPException(404, f"Preset '{req.preset_id}' not found")
            ref_text = preset.get("ref_text", "")
            try:
                audio_path = safe_join(_voices_dir, preset["file"])
            except ValueError:
                raise HTTPException(400, "Invalid preset audio path")
            if audio_path.exists():
                ref_audio_bytes = audio_path.read_bytes()
                ref_audio_filename = audio_path.name

    data = {
        "text": text,
        "ref_text": ref_text,
        "speed": str(req.speed),
        "cfg_strength": str(req.cfg_strength),
        "nfe_step": str(req.nfe_step),
        "sway_sampling_coef": str(req.sway_sampling_coef),
        "remove_silence": str(req.remove_silence).lower(),
        "seed": req.seed,
    }

    async def generate_and_stream():
        async with httpx.AsyncClient(timeout=120) as client:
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
                    raise HTTPException(500, f"TTS service error: {body.decode()[:200]}")
                async for chunk in resp.aiter_bytes(chunk_size=8192):
                    yield chunk

    return StreamingResponse(
        generate_and_stream(),
        media_type="audio/wav",
    )


@router.post("/transcribe")
async def external_transcribe(
    audio: UploadFile = File(...),
    language: str | None = Form(default=None),
):
    # Check size from Content-Length header before reading body
    if audio.size is not None and audio.size > MAX_AUDIO_SIZE:
        raise HTTPException(413, f"Audio exceeds {MAX_AUDIO_SIZE // (1024 * 1024)}MB limit")

    audio_bytes = await audio.read()

    if len(audio_bytes) > MAX_AUDIO_SIZE:
        raise HTTPException(413, f"Audio exceeds {MAX_AUDIO_SIZE // (1024 * 1024)}MB limit")

    # Auto-start Whisper STT if needed
    if _config and _arbiter:
        success, _was_running, err = await ensure_service_running(
            "whisper-stt", _supervisor, _db, _config, _arbiter,
        )
        if not success:
            raise HTTPException(503, err)

    endpoint = _get_service_endpoint("whisper-stt")
    if not endpoint:
        raise HTTPException(409, "Whisper STT service is not running")

    filename = audio.filename or "audio.wav"
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(
            f"{endpoint}/v1/audio/transcriptions",
            files={"file": (filename, audio_bytes, audio.content_type or "audio/wav")},
            data={"language": language} if language else {},
        )
        return resp.json()
