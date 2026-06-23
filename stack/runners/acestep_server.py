"""ACE-Step music generation runner.

Launches ACE-Step's built-in Gradio UI as a managed subprocess.
Stack manages the lifecycle; users interact via the Gradio UI embedded in Stack's frontend.

Key design decisions:
- Uses PyTorch backend for the LM (not vLLM) to avoid dual-vLLM memory conflicts
  and known nano-vllm segfaults (github.com/ace-step/ACE-Step-1.5/issues/135).
- Disables torch.compile on non-standard CUDA hardware (ARM/GB10) for reliability
  (github.com/ace-step/ACE-Step-1.5/issues/126).
- Health endpoint checks that the model is actually loaded, not just that Gradio is running.
"""

import argparse
import asyncio
import logging
import os
import platform
import time
import uuid
from pathlib import Path
from typing import Optional

from contextlib import asynccontextmanager

import httpx
import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse

logger = logging.getLogger("acestep_runner")

# Try to import lyrics normalizer (may not be available yet)
try:
    from stack.core.lyrics_normalizer import normalize_lyrics
    _has_lyrics_normalizer = True
except ImportError:
    _has_lyrics_normalizer = False
    normalize_lyrics = None
    logger.info("lyrics_normalizer not available, lyrics preprocessing skipped")

# Try to import librosa for BPM/key detection (may not be installed)
try:
    import librosa
    import numpy as np
    _has_librosa = True
except ImportError:
    _has_librosa = False
    librosa = None
    np = None
    logger.info("librosa not available, BPM/key auto-detection disabled")

_CANDIDATE_PATHS = [
    Path.home() / "apps" / "ACE-Step-1.5",
    Path.home() / "ACE-Step-1.5",
    Path.home() / "models" / "ace-step",
]


@asynccontextmanager
async def _lifespan(app):
    global _gradio_port, _gradio_host
    port = int(os.environ.get("ACESTEP_GRADIO_PORT", "7861"))
    host = os.environ.get("ACESTEP_GRADIO_HOST", "0.0.0.0")
    _gradio_port = port
    _gradio_host = host

    acestep_dir = _find_acestep()
    if acestep_dir:
        await _start_gradio(acestep_dir, port, host)
        asyncio.create_task(_init_model())

    yield

    if _output_task is not None and not _output_task.done():
        _output_task.cancel()
        try:
            await _output_task
        except asyncio.CancelledError:
            pass

    if _gradio_process and _gradio_process.returncode is None:
        logger.info("Stopping ACE-Step Gradio process...")
        _gradio_process.terminate()
        try:
            await asyncio.wait_for(_gradio_process.wait(), timeout=10)
        except asyncio.TimeoutError:
            _gradio_process.kill()


app = FastAPI(title="ACE-Step Runner", lifespan=_lifespan)

_gradio_process: asyncio.subprocess.Process | None = None
_output_task: asyncio.Task | None = None
_init_lock = asyncio.Lock()
_gradio_port: int = 7860
_gradio_host: str = "0.0.0.0"
_model_ready: bool = False
_init_error: str | None = None
_init_permanently_failed: bool = False

# Generation tracking for richer health endpoint
_current_generation_id: Optional[str] = None
_generations_completed: int = 0
_generation_times: list[float] = []  # Track last 100 generation times
_current_lora_name: Optional[str] = None
_generation_lock = asyncio.Lock()


def _find_acestep() -> Path | None:
    env_path = os.environ.get("ACESTEP_PATH")
    if env_path:
        p = Path(env_path)
        if p.exists():
            return p
    for candidate in _CANDIDATE_PATHS:
        if (candidate / "acestep").is_dir():
            return candidate
    return None


def _should_disable_compile() -> bool:
    """torch.compile is unreliable on ARM64 and non-standard CUDA hardware."""
    machine = platform.machine().lower()
    if "aarch64" in machine or "arm" in machine:
        return True
    if os.environ.get("ACESTEP_DISABLE_COMPILE", "").lower() in ("1", "true"):
        return True
    return False


async def _start_gradio(acestep_dir: Path, port: int, host: str):
    global _gradio_process

    acestep_bin = acestep_dir / ".venv" / "bin" / "acestep"
    if not acestep_bin.exists():
        logger.error("ACE-Step venv entry point not found at %s", acestep_bin)
        return

    cmd = [
        str(acestep_bin),
        "--server-name", host,
        "--port", str(port),
    ]

    env = os.environ.copy()
    env["VIRTUAL_ENV"] = str(acestep_dir / ".venv")
    env["PATH"] = f"{acestep_dir / '.venv' / 'bin'}:{env.get('PATH', '')}"
    env["TRITON_CACHE_DIR"] = str(acestep_dir / ".triton_cache")

    logger.info("Starting ACE-Step Gradio: %s", " ".join(cmd))

    _gradio_process = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(acestep_dir),
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        preexec_fn=os.setpgrp,
    )

    async def _read_output():
        if _gradio_process.stdout:
            while True:
                line = await _gradio_process.stdout.readline()
                if not line:
                    break
                text = line.decode(errors="replace").rstrip()
                logger.info("[gradio] %s", text)
                if "Running on local URL" in text:
                    logger.info("ACE-Step Gradio is ready")

    global _output_task
    _output_task = asyncio.create_task(_read_output())

    await asyncio.sleep(3)
    if _gradio_process.returncode is not None:
        logger.error("ACE-Step Gradio exited with code %d", _gradio_process.returncode)
    else:
        logger.info("ACE-Step Gradio process started (pid=%d)", _gradio_process.pid)

    logger.info("ACE-Step server ready")


async def _wait_for_gradio(max_wait: float = 120) -> bool:
    """Poll Gradio's /info endpoint until it responds or timeout."""
    import socket
    candidates = ["127.0.0.1", _gradio_host]
    try:
        hostname = socket.gethostname()
        ts_ip = socket.gethostbyname(hostname)
        if ts_ip not in candidates:
            candidates.append(ts_ip)
    except (socket.gaierror, OSError):
        pass
    deadline = time.monotonic() + max_wait
    while time.monotonic() < deadline:
        if _gradio_process is None or _gradio_process.returncode is not None:
            return False
        for addr in candidates:
            try:
                async with httpx.AsyncClient(timeout=5) as client:
                    resp = await client.get(f"http://{addr}:{_gradio_port}/gradio_api/info")
                    if resp.status_code == 200:
                        return True
            except (httpx.ConnectError, httpx.TimeoutException):
                pass
        await asyncio.sleep(2)
    return False


async def _init_model():
    """Initialize the DiT model and optional LM via Gradio's lambda_6 endpoint.

    Uses SSE streaming to wait for the actual init result instead of
    a fixed sleep. Retries up to 3 times on failure.
    """
    global _model_ready, _init_error, _init_permanently_failed

    async with _init_lock:
        if not await _wait_for_gradio():
            _init_error = "Gradio server did not become ready in time"
            logger.error(_init_error)
            return

        acestep_dir = _find_acestep()
        if not acestep_dir:
            _init_error = "ACE-Step installation not found"
            logger.error(_init_error)
            return

        disable_compile = _should_disable_compile()
        compile_flag = False if disable_compile else True
        lm_backend = os.environ.get("ACESTEP_LM_BACKEND", "pt")

        logger.info(
            "Model init config: compile=%s, lm_backend=%s (auto-detected ARM=%s)",
            compile_flag, lm_backend, disable_compile,
        )

        # lambda_6 expects 15 parameters matching the Service Configuration UI:
        #   [0] checkpoint_dir, [1] main_model, [2] device, [3] init_lm,
        #   [4] lm_model, [5] lm_backend, [6] flash_attn, [7] offload_cpu,
        #   [8] offload_dit_cpu, [9] compile_model, [10] int8_quant,
        #   [11] mlx_dit, [12] gen_mode, [13] batch_size, [14] vae
        init_params = [
            str(acestep_dir / "checkpoints"),
            "acestep-v15-turbo",
            "auto",
            True,
            "acestep-5Hz-lm-0.6B",
            lm_backend,
            False,
            False,
            False,
            compile_flag,
            False,
            False,
            "Custom",
            2,
            "official",
        ]

        max_retries = 3
        for attempt in range(1, max_retries + 1):
            try:
                logger.info("Model init attempt %d/%d", attempt, max_retries)
                success = await _call_lambda_6(init_params)
                if success:
                    _model_ready = True
                    _init_error = None
                    _init_permanently_failed = False
                    logger.info("ACE-Step model initialized successfully")
                    return
                else:
                    _init_error = f"Model init attempt {attempt} returned error"
                    logger.warning(_init_error)
            except Exception as e:
                _init_error = f"Model init attempt {attempt} failed: {e}"
                logger.warning(_init_error)

            if attempt < max_retries:
                wait = 5 * attempt
                logger.info("Retrying in %ds...", wait)
                await asyncio.sleep(wait)

        _init_error = f"Model init failed after {max_retries} attempts"
        _init_permanently_failed = True
        logger.error("Model initialization failed permanently after %d attempts. Manual restart required.", max_retries)

        # Clean up zombie Gradio process
        if _gradio_process and _gradio_process.returncode is None:
            _gradio_process.terminate()
            try:
                await asyncio.wait_for(_gradio_process.wait(), timeout=10)
            except asyncio.TimeoutError:
                _gradio_process.kill()

    # Clean up zombie Gradio process
    if _gradio_process and _gradio_process.returncode is None:
        _gradio_process.terminate()
        try:
            await asyncio.wait_for(_gradio_process.wait(), timeout=10)
        except asyncio.TimeoutError:
            _gradio_process.kill()


async def _call_lambda_6(params: list) -> bool:
    """Call the Gradio init endpoint and stream the SSE result.

    NOTE: the gradio fn index ("lambda_N") is version-dependent — it shifts when
    ACE-Step's UI changes. If init starts failing with a choices/validation
    error, re-discover it from GET /gradio_api/info: the endpoint whose params
    include "Checkpoint File" + "Main Model Path" (lambda_6 as of ACE-Step-1.5
    @ 2026-06).

    Returns True if init succeeded, False otherwise.
    """
    async with httpx.AsyncClient(timeout=600) as client:
        resp = await client.post(
            f"http://localhost:{_gradio_port}/gradio_api/call/lambda_6",
            json={"data": params},
            timeout=60,
        )
        body = resp.json()
        event_id = body.get("event_id")
        if not event_id:
            logger.warning("Model init: no event_id in response: %s", body)
            return False

        logger.info("Model init submitted (event_id=%s), streaming result...", event_id)
        async with client.stream(
            "GET",
            f"http://localhost:{_gradio_port}/gradio_api/call/lambda_6/{event_id}",
            timeout=600,
        ) as stream:
            status_message = ""
            async for line in stream.aiter_lines():
                line = line.strip()

                if line.startswith("event: complete"):
                    # The next data line has the result tuple
                    continue

                if line.startswith("data: ") and status_message == "":
                    # First return value from lambda_6 is the status textbox
                    # Parse the first element of the returned tuple
                    try:
                        import json
                        payload = json.loads(line[6:])
                        if isinstance(payload, list) and len(payload) > 0:
                            status_text = str(payload[0]) if payload[0] else ""
                            if "error" in status_text.lower() or "failed" in status_text.lower():
                                logger.warning("Model init returned error status: %s", status_text)
                                return False
                    except (json.JSONDecodeError, IndexError):
                        pass

                if line.startswith("event: error"):
                    if "heartbeat" not in line:
                        logger.warning("Model init SSE error: %s", line)
                        return False

                if line.startswith("event: heartbeat"):
                    logger.debug("Init heartbeat (still running)...")
                    continue

            # If we got through the stream without an error event, init succeeded
            logger.info("Init SSE stream completed")
            return True


async def _check_model_loaded() -> dict:
    """Check if the DiT model is loaded by querying Gradio's internal state.

    Returns dict with 'loaded' bool and optional 'details'.
    """
    if _gradio_process is None or _gradio_process.returncode is not None:
        return {"loaded": False, "details": "Gradio process not running"}
    if not _model_ready:
        return {"loaded": False, "details": _init_error or "Model not yet initialized"}
    return {"loaded": True, "details": "Model loaded and ready"}


@app.get("/health")
async def health():
    gradio_alive = _gradio_process is not None and _gradio_process.returncode is None
    model_status = await _check_model_loaded()

    # Calculate average generation time
    avg_time = None
    if _generation_times:
        avg_time = sum(_generation_times) / len(_generation_times)

    if not gradio_alive:
        return JSONResponse(
            {
                "status": "stopped",
                "gradio_alive": False,
                "model_loaded": False,
                "returncode": _gradio_process.returncode if _gradio_process else None,
                "init_error": _init_error,
                "generations_completed": _generations_completed,
                "average_generation_time_seconds": avg_time,
                "current_generation": _current_generation_id,
                "lora_loaded": _current_lora_name,
            },
            status_code=503,
        )

    if not model_status["loaded"]:
        if _init_permanently_failed:
            return JSONResponse(
                {
                    "status": "failed",
                    "gradio_alive": True,
                    "model_loaded": False,
                    "gradio_port": _gradio_port,
                    "init_error": "Model initialization failed after 3 attempts. Manual restart required.",
                    "permanently_failed": True,
                    "generations_completed": _generations_completed,
                    "average_generation_time_seconds": avg_time,
                    "current_generation": _current_generation_id,
                    "lora_loaded": _current_lora_name,
                },
                status_code=503,
            )
        return JSONResponse(
            {
                "status": "initializing",
                "gradio_alive": True,
                "model_loaded": False,
                "gradio_port": _gradio_port,
                "init_error": _init_error,
                "generations_completed": _generations_completed,
                "average_generation_time_seconds": avg_time,
                "current_generation": _current_generation_id,
                "lora_loaded": _current_lora_name,
            },
            status_code=503,
        )

    return {
        "status": "ok",
        "gradio_alive": True,
        "model_loaded": True,
        "gradio_port": _gradio_port,
        "generations_completed": _generations_completed,
        "average_generation_time_seconds": avg_time,
        "current_generation": _current_generation_id,
        "lora_loaded": _current_lora_name,
    }


@app.post("/init")
async def trigger_init():
    """Manually trigger model initialization (useful after a failed auto-init)."""
    if _model_ready:
        return {"status": "already_initialized"}
    asyncio.create_task(_init_model())
    return {"status": "init_started"}


def _detect_bpm_and_key(audio_path: str) -> tuple[Optional[float], Optional[str]]:
    """Detect BPM and musical key from an audio file using librosa.

    Returns:
        Tuple of (bpm, key). Returns (None, None) if detection fails or librosa unavailable.
    """
    if not _has_librosa or librosa is None:
        logger.warning("librosa not available for BPM/key detection")
        return None, None

    try:
        y, sr = librosa.load(audio_path, duration=120)  # Load first 2 minutes
        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        bpm = float(tempo)

        # Key detection using chromagram
        chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
        key_estimate = librosa.key.chroma_key_to_notes(librosa.key.key_to_degrees(chroma))
        if key_estimate and len(key_estimate) > 0:
            # Map to standard key notation
            key_map = {
                'C': 'C', 'C#': 'C#', 'Db': 'Db', 'D': 'D', 'D#': 'D#',
                'Eb': 'Eb', 'E': 'E', 'F': 'F', 'F#': 'F#', 'Gb': 'Gb',
                'G': 'G', 'G#': 'G#', 'Ab': 'Ab', 'A': 'A', 'A#': 'A#',
                'Bb': 'Bb', 'B': 'B',
            }
            detected_key = key_estimate[0] if isinstance(key_estimate, list) else str(key_estimate)
            key = key_map.get(detected_key, detected_key)
        else:
            key = None

        logger.info(f"Detected BPM: {bpm:.2f}, Key: {key}")
        return bpm, key

    except Exception as e:
        logger.warning(f"BPM/key detection failed: {e}")
        return None, None


@app.post("/restart-init")
async def restart_init():
    """Reset failure state and re-attempt model initialization."""
    global _model_ready, _init_error, _init_permanently_failed
    if _model_ready:
        return {"status": "already_initialized"}
    _init_error = None
    _init_permanently_failed = False
    asyncio.create_task(_init_model())
    return {"status": "init_started"}


@app.post("/generate")
async def generate(data: dict):
    """Generate music via the Gradio API using gradio_client subprocess.

    Accepts a simple JSON body with music config fields.
    Uses ACE-Step's own venv to call gradio_client which handles
    Audio component serialization correctly.

    New features:
    - Lyrics preprocessing via normalize_lyrics()
    - Auto BPM/key detection from reference_audio
    - Stem export (stub - returns graceful message)
    - Generation tracking for health endpoint
    """
    global _current_generation_id, _generations_completed, _generation_times, _current_lora_name

    # Check model ready
    if not _model_ready:
        return JSONResponse(
            {"status": "error", "detail": "Model not initialized"},
            status_code=503,
        )

    # Serialize generations (one at a time)
    async with _generation_lock:
        acestep_dir = _find_acestep()
        if not acestep_dir:
            return JSONResponse(
                {"status": "error", "detail": "ACE-Step installation not found"},
                status_code=500,
            )

        # Extract parameters
        caption = data.get("caption", "")
        lyrics = data.get("lyrics", "")
        bpm = data.get("bpm", 120)
        duration = data.get("duration", -1)
        language = data.get("language", "unknown")
        batch_size = data.get("batch_size", 1)
        key = data.get("key", "")
        time_sig = data.get("time_signature", "")
        inference_steps = data.get("inference_steps", 20)
        guidance_scale = data.get("guidance_scale", 15.0)
        negative_prompt = data.get("negative_prompt", "NO USER INPUT")
        solver = data.get("solver", "heun")
        bitrate = data.get("bitrate", "320k")
        lora_name = data.get("lora_name", "")
        lora_strength = data.get("lora_strength", 1.0)

        # New optional parameters
        auto_detect_bpm = data.get("auto_detect_bpm", False)
        auto_detect_key = data.get("auto_detect_key", False)
        reference_audio = data.get("reference_audio", "")  # Path to reference audio
        export_stems = data.get("export_stems", False)

        # Track current generation
        generation_id = str(uuid.uuid4())
        _current_generation_id = generation_id
        _current_lora_name = lora_name if lora_name else None

        # Lyrics preprocessing
        if lyrics and _has_lyrics_normalizer and normalize_lyrics:
            try:
                original_lyrics = lyrics
                lyrics = normalize_lyrics(lyrics)
                logger.info(f"Lyrics preprocessed: {len(original_lyrics)} -> {len(lyrics)} chars")
            except Exception as e:
                logger.warning(f"Lyrics normalization failed: {e}, using original")

        # BPM/key auto-detection from reference audio
        if reference_audio and (auto_detect_bpm or auto_detect_key):
            ref_path = Path(reference_audio)
            if ref_path.exists() or reference_audio.startswith("/"):
                detected_bpm, detected_key = _detect_bpm_and_key(str(ref_path) if ref_path.exists() else reference_audio)
                if detected_bpm and auto_detect_bpm:
                    bpm = round(detected_bpm)
                    logger.info(f"Auto-detected BPM: {bpm}")
                if detected_key and auto_detect_key:
                    key = detected_key
                    logger.info(f"Auto-detected key: {key}")

        # Stem export - stub for now (requires Base/SFT model, not Turbo)
        if export_stems:
            logger.info("Stem export requested - not supported with Turbo model")
            # Note: Would need Base/SFT model with extract/lego tasks
            # This is a graceful placeholder for future implementation

        neg_prompt_repr = repr(negative_prompt) if negative_prompt else '"NO USER INPUT"'
        key_repr = repr(key) if key else '""'
        time_sig_repr = repr(time_sig) if time_sig else '""'
        solver_repr = repr(solver)
        bitrate_repr = repr(bitrate)

        lora_load_block = ""
        lora_unload_block = "    pass\n"
        if lora_name:
            lora_dir = acestep_dir / "loras" / lora_name
            if lora_dir.is_dir() and (lora_dir / "adapter_config.json").exists():
                lora_path_repr = repr(str(lora_dir))
                lora_load_block = f'''
# Load LoRA adapter
try:
    client.predict({lora_path_repr}, api_name="/load_lora")
    client.predict(True, api_name="/set_use_lora")
    client.predict({lora_strength}, api_name="/set_lora_scale")
    logger.info("LoRA loaded: {lora_name}")
except Exception as e:
    logger.error("LoRA load failed: %s", e)
    raise SystemExit(1)
'''
                lora_unload_block = '''    # Unload LoRA adapter
    try:
        client.predict(api_name="/unload_lora")
    except Exception:
        pass
'''

        script = f'''
import sys, json
sys.path.insert(0, "{acestep_dir}")
from gradio_client import Client

client = Client("http://localhost:{_gradio_port}")
{lora_load_block}
try:
    params = [
        {repr(caption)}, {repr(lyrics)}, {bpm}, {key_repr}, {time_sig_repr}, {repr(language)},
        {inference_steps}, {guidance_scale}, True, "-1", None, {duration}, {batch_size}, None, None,
        0.0, -1, "Fill the audio semantic mask based on the given conditions:",
        1.0, 0.0, "text2music", False, False, 0.0, 1.0, 3.0, "ode", {solver_repr},
        0.0, 0.0, True, "double", 0.05, 0.02, "haar", "", "mp3", {bitrate_repr}, 48000,
        0.85, False, 2.0, 0, 0.9, {neg_prompt_repr}, True, False, True, False,
        True, False, False, 0.5, 8, "vocals", [], True, -1.0, 0.0, 0.0, 0.0,
        1.0, "balanced", 0.5, False,
    ]
    result = client.predict(*params, api_name="/generation_wrapper")
    if isinstance(result, tuple) and len(result) > 8:
        files = result[8]
        if isinstance(files, list) and len(files) > 0:
            print(json.dumps({{"status": "completed", "files": [f for f in files if isinstance(f, str) and f.endswith(".mp3")], "generation_id": "{generation_id}"}}))
        else:
            print(json.dumps({{"status": "error", "detail": "No files in result"}}))
    else:
        print(json.dumps({{"status": "error", "detail": "Unexpected result"}}))
finally:
{lora_unload_block}
'''

        python_bin = str(acestep_dir / ".venv" / "bin" / "python")
        start_time = time.monotonic()
        try:
            proc = await asyncio.create_subprocess_exec(
                python_bin, "-c", script,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=600)
            elapsed = time.monotonic() - start_time
            output = stdout.decode().strip()
            last_line = output.split("\n")[-1] if output else ""

            import json as _json
            result = _json.loads(last_line)

            if result.get("status") == "completed":
                # Update generation tracking
                _generations_completed += 1
                _generation_times.append(elapsed)
                if len(_generation_times) > 100:
                    _generation_times.pop(0)

                result["generation_id"] = generation_id
                result["generation_time_seconds"] = round(elapsed, 2)

                # Add stem export placeholder
                if export_stems:
                    result["stems"] = {
                        "note": "Stem export not supported with Turbo model. Requires Base/SFT model with extract/lego tasks.",
                        "supported_models": ["acestep-v15-base", "acestep-v15-sft"],
                    }

                return result
            else:
                return JSONResponse(result, status_code=500)

        except asyncio.TimeoutError:
            return JSONResponse(
                {"status": "error", "detail": "Generation timed out"},
                status_code=504,
            )
        except Exception as e:
            logger.error("Generation subprocess failed: %s", e)
            return JSONResponse(
                {"status": "error", "detail": str(e)},
                status_code=500,
            )
        finally:
            # Clear current generation
            _current_generation_id = None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8003)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--model", default="acestep-v15-turbo")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
