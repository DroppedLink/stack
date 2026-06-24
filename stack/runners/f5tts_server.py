"""FastAPI server wrapping F5-TTS for text-to-speech with voice cloning.

Usage:
    python -m stack.runners.f5tts_server --port 8002
"""

import argparse
import asyncio
import base64
import importlib.util
import io
import logging
import os
import tempfile
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

import numpy as np

import uvicorn
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

logger = logging.getLogger("f5tts-server")

# Set up file logging for debugging TTS input/output
_tts_log = logging.getLogger("tts-debug")
_tts_log.setLevel(logging.DEBUG)
_fh = logging.FileHandler("/tmp/stack_tts_debug.log", mode="a")
_fh.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
_tts_log.addHandler(_fh)

_pipeline = None
_default_ref: str | None = None


def _normalize_volume(audio: np.ndarray, target_rms: float = 0.1) -> np.ndarray:
    """Apply RMS normalization to ensure consistent loudness across outputs."""
    rms = np.sqrt(np.mean(audio ** 2))
    if rms < 1e-6:
        return audio  # near-silence, leave unchanged
    gain = min(target_rms / rms, 10.0)  # cap at 10x to avoid extreme amplification
    return audio * gain


def _trim_hallucination(audio: np.ndarray, sr: int, gen_text: str) -> np.ndarray:
    """Trim hallucinated content after the main speech.

    F5-TTS often generates extra speech after the intended text. We estimate
    the expected duration from the word count and trim at the first long
    silence gap after roughly that duration.
    """
    word_count = len(gen_text.split())
    # ~2.5 chars/sec is typical English speech rate at speed=1.0
    estimated_duration = max(1.0, len(gen_text) / 13.0)
    # Allow 50% overshoot before looking for a silence gap
    max_before_trim = estimated_duration * 1.8

    if len(audio) / sr <= max_before_trim + 0.5:
        return audio  # output is reasonable, no trimming needed

    # Find silence gaps after the estimated speech end
    window_ms = 150  # 150ms window for silence detection
    window_samples = int(sr * window_ms / 1000)
    threshold = 0.01

    search_start = int(estimated_duration * 0.7 * sr)  # don't trim too early
    search_end = min(len(audio), int(max_before_trim * sr))

    for offset in range(search_start, search_end - window_samples, window_samples // 2):
        chunk = audio[offset:offset + window_samples]
        rms = np.sqrt(np.mean(chunk ** 2))
        if rms < threshold:
            # Found silence — trim here plus a small pad
            trim_point = min(offset + int(sr * 0.1), len(audio))
            _tts_log.info("TRIM %d samples (%.1fs) -> %d samples (%.1fs) for %d words (est %.1fs)",
                         len(audio), len(audio)/sr, trim_point, trim_point/sr, word_count, estimated_duration)
            return audio[:trim_point]

    # No silence found in range — just use estimated duration with padding
    trim_point = min(int(max_before_trim * sr), len(audio))
    _tts_log.info("TRIM_FALLBACK %d -> %d samples for %d words", len(audio), trim_point, word_count)
    return audio[:trim_point]


_DEFAULT_REF_TEXT = "Some call me nature, others call me mother nature."


async def _transcribe_audio(audio_path: str) -> str:
    """Transcribe audio using the Whisper STT service on port 8010."""
    try:
        import httpx
        async with httpx.AsyncClient(timeout=30.0) as client:
            with open(audio_path, "rb") as f:
                resp = await client.post(
                    "http://localhost:8010/v1/audio/transcriptions",
                    files={"file": (Path(audio_path).name, f)},
                    data={"language": "en"},
                )
            resp.raise_for_status()
            text = resp.json().get("text", "").strip()
            if text:
                _tts_log.info("AUTO-TRANSCRIBE ref_text=%r", text)
            return text
    except Exception as e:
        logger.warning("Auto-transcription failed: %s", e)
        _tts_log.info("AUTO-TRANSCRIBE failed: %s", e)
        return ""


async def _resolve_ref_text(ref_text: str, custom_audio_path: str | None) -> str:
    """Resolve reference text: use provided text, auto-transcribe, or fall back to default."""
    if ref_text:
        return ref_text
    if custom_audio_path:
        transcribed = await _transcribe_audio(custom_audio_path)
        if transcribed:
            return transcribed
    return _DEFAULT_REF_TEXT


@contextmanager
def _temp_ref_file(suffix: str, writer):
    """Write uploaded reference audio to a NamedTemporaryFile, yielding its path.

    ``writer`` is called with the open file handle to write the bytes. The temp
    file is unlinked on exit. If writing fails, the partial file is cleaned up
    before the exception propagates.
    """
    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    try:
        writer(tmp)
        tmp.close()
    except Exception:
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)
        raise
    try:
        yield tmp.name
    finally:
        Path(tmp.name).unlink(missing_ok=True)


async def _run_synthesis(text, ref_audio_path, ref_text, ref, params, tag, in_executor=False):
    """Resolve ref text, run inference, normalize/trim, and log — shared by all endpoints.

    ``params`` holds the per-request infer kwargs (speed, cfg_strength, nfe_step,
    sway_sampling_coef, remove_silence, seed, cross_fade_duration). When
    ``in_executor`` is True the (blocking) infer call runs in a thread executor.
    Returns ``(audio, sr)``.
    """
    resolved_ref_text = await _resolve_ref_text(ref_text, ref_audio_path)
    _tts_log.info("INFER [%s] gen_text=%r  ref_text=%r  ref_file=%r  cfg=%.1f  nfe=%d  speed=%.1f",
                 tag, text, resolved_ref_text, ref, params["cfg_strength"], params["nfe_step"], params["speed"])
    logger.info("INFER [%s] gen_text=%r  ref_text=%r  ref_file=%r  cfg=%.1f  nfe=%d  speed=%.1f",
                 tag, text, resolved_ref_text, ref, params["cfg_strength"], params["nfe_step"], params["speed"])

    def _infer():
        return _pipeline.infer(
            ref_file=ref,
            ref_text=resolved_ref_text,
            gen_text=text,
            speed=params["speed"],
            cfg_strength=params["cfg_strength"],
            nfe_step=params["nfe_step"],
            sway_sampling_coef=params["sway_sampling_coef"],
            remove_silence=params["remove_silence"],
            seed=params["seed"],
            cross_fade_duration=params["cross_fade_duration"],
        )

    if in_executor:
        loop = asyncio.get_event_loop()
        audio, sr, _ = await loop.run_in_executor(None, _infer)
    else:
        audio, sr, _ = _infer()

    audio = _normalize_volume(audio)
    audio = _trim_hallucination(audio, sr, text)
    _tts_log.info("INFER [%s] done — %.2fs audio, %d samples", tag, len(audio) / sr, len(audio))
    logger.info("INFER [%s] done — %.2fs audio, %d samples", tag, len(audio) / sr, len(audio))
    return audio, sr


def _encode_wav(audio, sr) -> bytes:
    """Encode audio to an in-memory WAV byte string."""
    import soundfile as sf
    buf = io.BytesIO()
    sf.write(buf, audio, sr, format="WAV")
    buf.seek(0)
    return buf.read()


class SynthesizeRequest(BaseModel):
    text: str
    ref_audio: str | None = None
    ref_text: str = ""
    speed: float = 1.0
    cfg_strength: float = 1.0
    nfe_step: int = 32
    sway_sampling_coef: float = -1.0
    remove_silence: bool = False
    seed: int | None = None
    cross_fade_duration: float = 0.15


@asynccontextmanager
async def lifespan(app):
    global _pipeline
    import asyncio
    from f5_tts.api import F5TTS
    logger.info("Loading F5-TTS model (may download on first run)...")
    loop = asyncio.get_event_loop()
    _pipeline = await loop.run_in_executor(
        None, lambda: F5TTS(ckpt_file="", vocab_file="")
    )
    logger.info("F5-TTS model loaded")

    # Resolve default reference audio shipped with f5_tts
    from pathlib import Path as _P
    _ref = _P(__file__).resolve().parent.parent.parent / ".venv/lib/python3.12/site-packages/f5_tts/infer/examples/basic/basic_ref_en.wav"
    if not _ref.exists():
        _ref = _P(importlib.util.find_spec("f5_tts").submodule_search_locations[0]) / "infer/examples/basic/basic_ref_en.wav"
    if _ref.exists():
        globals()["_default_ref"] = str(_ref)
        logger.info("Default reference audio: %s", _default_ref)
    else:
        logger.warning("No default reference audio found")

    yield


app = FastAPI(title="Stack F5-TTS Server", lifespan=lifespan)


@app.post("/v1/audio/speech")
async def synthesize_simple(request: SynthesizeRequest):
    if _pipeline is None:
        return Response(content='{"error": "Model not loaded"}', status_code=503, media_type="application/json")

    params = {
        "speed": request.speed,
        "cfg_strength": request.cfg_strength,
        "nfe_step": request.nfe_step,
        "sway_sampling_coef": request.sway_sampling_coef,
        "remove_silence": request.remove_silence,
        "seed": request.seed,
        "cross_fade_duration": request.cross_fade_duration,
    }

    if request.ref_audio:
        audio_bytes = base64.b64decode(request.ref_audio)
        with _temp_ref_file(".wav", lambda tmp: tmp.write(audio_bytes)) as ref_audio_path:
            ref = ref_audio_path or _default_ref
            if not ref:
                return Response(content='{"error": "No reference audio available"}', status_code=503, media_type="application/json")
            audio, sr = await _run_synthesis(
                request.text, ref_audio_path, request.ref_text, ref, params, "speech",
            )
            wav = _encode_wav(audio, sr)
    else:
        ref = _default_ref
        if not ref:
            return Response(content='{"error": "No reference audio available"}', status_code=503, media_type="application/json")
        audio, sr = await _run_synthesis(
            request.text, None, request.ref_text, ref, params, "speech",
        )
        wav = _encode_wav(audio, sr)

    return Response(
        content=wav,
        media_type="audio/wav",
        headers={"Content-Disposition": "attachment; filename=speech.wav"},
    )


@app.post("/v1/audio/speech/upload")
async def synthesize_upload(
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
):
    if _pipeline is None:
        return Response(content='{"error": "Model not loaded"}', status_code=503, media_type="application/json")

    params = {
        "speed": speed,
        "cfg_strength": cfg_strength,
        "nfe_step": nfe_step,
        "sway_sampling_coef": sway_sampling_coef,
        "remove_silence": remove_silence,
        "seed": int(seed) if seed and seed.strip().isdigit() else None,
        "cross_fade_duration": cross_fade_duration,
    }

    if ref_audio:
        suffix = Path(ref_audio.filename or ".wav").suffix
        data = await ref_audio.read()
        with _temp_ref_file(suffix, lambda tmp: tmp.write(data)) as ref_audio_path:
            ref = ref_audio_path or _default_ref
            if not ref:
                return Response(content='{"error": "No reference audio available"}', status_code=503, media_type="application/json")
            audio, sr = await _run_synthesis(
                text, ref_audio_path, ref_text, ref, params, "upload",
            )
            wav = _encode_wav(audio, sr)
    else:
        ref = _default_ref
        if not ref:
            return Response(content='{"error": "No reference audio available"}', status_code=503, media_type="application/json")
        audio, sr = await _run_synthesis(
            text, None, ref_text, ref, params, "upload",
        )
        wav = _encode_wav(audio, sr)

    return Response(
        content=wav,
        media_type="audio/wav",
    )


@app.post("/v1/audio/speech/stream")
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
    ref_audio: UploadFile | None = File(default=None),
    chunk_size: int = Form(default=8192),
):
    """Stream synthesized audio in chunks for real-time playback."""
    if _pipeline is None:
        return Response(content='{"error": "Model not loaded"}', status_code=503, media_type="application/json")

    params = {
        "speed": speed,
        "cfg_strength": cfg_strength,
        "nfe_step": nfe_step,
        "sway_sampling_coef": sway_sampling_coef,
        "remove_silence": remove_silence,
        "seed": int(seed) if seed and seed.strip().isdigit() else None,
        "cross_fade_duration": cross_fade_duration,
    }

    if ref_audio:
        suffix = Path(ref_audio.filename or ".wav").suffix
        data = await ref_audio.read()
        with _temp_ref_file(suffix, lambda tmp: tmp.write(data)) as ref_audio_path:
            ref = ref_audio_path or _default_ref
            if not ref:
                return Response(content='{"error": "No reference audio available"}', status_code=503, media_type="application/json")
            audio, sr = await _run_synthesis(
                text, ref_audio_path, ref_text, ref, params, "stream", in_executor=True,
            )
            wav = _encode_wav(audio, sr)
    else:
        ref = _default_ref
        if not ref:
            return Response(content='{"error": "No reference audio available"}', status_code=503, media_type="application/json")
        audio, sr = await _run_synthesis(
            text, None, ref_text, ref, params, "stream", in_executor=True,
        )
        wav = _encode_wav(audio, sr)

    buf = io.BytesIO(wav)

    async def chunk_generator():
        while True:
            chunk = buf.read(chunk_size)
            if not chunk:
                break
            yield chunk

    return StreamingResponse(
        chunk_generator(),
        media_type="audio/wav",
        headers={"X-Sample-Rate": str(sr), "X-Duration": str(round(len(audio) / sr, 2))},
    )


@app.get("/health")
async def health():
    return {"status": "ok", "model_loaded": _pipeline is not None}


@app.get("/voices")
async def list_voices():
    return {
        "default": "F5-TTS default voice (no cloning)",
        "clone": "Provide reference audio to clone any voice",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8002)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--model", default="F5-TTS")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
