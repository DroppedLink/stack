"""FastAPI server wrapping faster-whisper for speech-to-text.

Provides an OpenAI-compatible /v1/audio/transcriptions endpoint.

Usage:
    python -m stack.runners.whisper_server --port 8001 --model large-v3
"""

import argparse
import logging
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, UploadFile, Form
from fastapi.responses import JSONResponse
from faster_whisper import WhisperModel

logger = logging.getLogger("whisper-server")
_model: WhisperModel | None = None


@asynccontextmanager
async def lifespan(app):
    global _model
    import asyncio
    model_name = app.state.model_name
    logger.info("Loading whisper model: %s", model_name)
    loop = asyncio.get_event_loop()
    _model = await loop.run_in_executor(
        None,
        lambda: WhisperModel(model_name, device="cpu", compute_type="int8"),
    )
    logger.info("Whisper model loaded")
    yield


app = FastAPI(title="Stack Whisper Server", lifespan=lifespan)


ALLOWED_EXTENSIONS = {'.wav', '.mp3', '.ogg', '.flac', '.webm', '.m4a', '.aac'}


@app.post("/v1/audio/transcriptions")
async def transcribe(
    file: UploadFile = File(...),
    model: str = Form(default="whisper-large-v3"),
    language: str | None = Form(default=None),
):
    if _model is None:
        return JSONResponse({"error": "Model not loaded"}, status_code=503)

    suffix = Path(file.filename or "audio.wav").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        return JSONResponse(
            {"error": f"Unsupported audio format: {suffix!r}. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}"},
            status_code=400,
        )
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    try:
        segments, info = _model.transcribe(
            tmp_path,
            language=language,
            beam_size=5,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500, "speech_pad_ms": 200},
            condition_on_previous_text=False,
        )
        text = " ".join(seg.text.strip() for seg in segments)
        return {
            "text": text.strip(),
            "language": info.language,
            "language_probability": info.language_probability,
            "duration": info.duration,
        }
    finally:
        Path(tmp_path).unlink(missing_ok=True)


@app.get("/health")
async def health():
    return {"status": "ok", "model_loaded": _model is not None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--model", default="large-v3")
    args = parser.parse_args()

    app.state.model_name = args.model

    logging.basicConfig(level=logging.INFO)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
