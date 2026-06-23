"""ACE-Step music generation runner.

Launches ACE-Step's built-in REST API server (``acestep.api_server``) as a
managed subprocess and proxies Stack's ``/generate`` to its stable JSON
endpoints. Stack manages the lifecycle; this runner exposes the small HTTP
surface the control plane expects (``/health``, ``/generate``, ``/init``).

Why the REST API instead of the Gradio client:
- ACE-Step's Gradio ``/generation_wrapper`` takes ~70 *positional* arguments
  whose order/count shifts between releases — a brittle whack-a-mole. The
  ``acestep.api_server`` REST endpoints take a *named* JSON schema
  (``GenerateMusicRequest``) that is stable across UI changes.
- ``POST /release_task`` enqueues a job and returns a ``task_id``;
  ``POST /query_result`` polls it; the result carries the absolute on-disk path
  of the rendered audio, which is exactly what Stack copies out.

Key design decisions:
- PyTorch LM backend (``ACESTEP_LM_BACKEND=pt``) to avoid dual-vLLM memory
  conflicts and known nano-vllm segfaults
  (github.com/ace-step/ACE-Step-1.5/issues/135).
- torch.compile disabled on ARM/GB10 for reliability
  (github.com/ace-step/ACE-Step-1.5/issues/126).
- Eager model load at startup (``ACESTEP_NO_INIT=false``) so ``/health``
  reflects true readiness rather than "server up but model cold".

LoRA: ACE-Step's REST schema has no per-request LoRA field, but the server
exposes global adapter endpoints (POST /v1/lora/{load,unload,scale,toggle}).
LoRA state is global to the loaded DiT, so before each generation we reconcile
the loaded adapter to the requested ``lora_name`` (load/unload/scale) inside the
generation lock that already serializes jobs on the single-worker queue.

Limitations vs the old Gradio path:
- On aarch64, ACE-Step cannot encode MP3 (torchcodec is excluded on ARM and its
  MP3 path refuses to fall back to soundfile), so we render a soundfile-backed
  WAV and transcode to MP3 with the system ffmpeg to honor Stack's contract.
"""

import argparse
import asyncio
import json
import logging
import os
import platform
import signal
import tempfile
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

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

# lyrics that ACE-Step treats as "instrumental" (acestep/api/server_utils.py)
_INSTRUMENTAL_MARKERS = {"", "[inst]", "[instrumental]"}

# ACE-Step audio format requested from the API server. WAV uses the soundfile
# backend, which is the only reliable encoder on aarch64 (no torchcodec). We
# transcode the rendered WAV to MP3 below.
_ACE_OUTPUT_FORMAT = "wav"


@asynccontextmanager
async def _lifespan(app):
    """Launch the ACE-Step REST API server and kick off model init in the
    background so this runner's ``/health`` answers immediately (reporting
    ``initializing``) instead of blocking the event loop during model load."""
    global _init_task

    acestep_dir = _find_acestep()
    if acestep_dir:
        _init_task = asyncio.create_task(_init_model())
    else:
        logger.error(
            "ACE-Step installation not found (set ACESTEP_PATH); runner will report unavailable"
        )

    yield

    if _init_task is not None and not _init_task.done():
        _init_task.cancel()
        try:
            await _init_task
        except asyncio.CancelledError:
            pass

    if _output_task is not None and not _output_task.done():
        _output_task.cancel()
        try:
            await _output_task
        except asyncio.CancelledError:
            pass

    await _terminate_api()


app = FastAPI(title="ACE-Step Runner", lifespan=_lifespan)

_api_process: asyncio.subprocess.Process | None = None
_output_task: asyncio.Task | None = None
_init_task: asyncio.Task | None = None
_init_lock = asyncio.Lock()

_api_port: int = 8062
_api_host: str = "127.0.0.1"
_model_name: str = "acestep-v15-turbo"

_model_ready: bool = False
_llm_ready: bool = False
_loaded_model: str | None = None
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


def _api_base() -> str:
    return f"http://127.0.0.1:{_api_port}"


def _reap_port(port: int) -> None:
    """Best-effort kill of any process already listening on the internal API
    port. Guards against orphaned ACE-Step servers from a prior hard kill
    (this runner detaches the API server into its own session)."""
    try:
        import psutil
    except ImportError:
        return

    victims = []
    try:
        for conn in psutil.net_connections(kind="inet"):
            if (
                conn.laddr
                and conn.laddr.port == port
                and conn.status == psutil.CONN_LISTEN
                and conn.pid
            ):
                victims.append(conn.pid)
    except (psutil.AccessDenied, RuntimeError):
        return

    for pid in set(victims):
        try:
            p = psutil.Process(pid)
            logger.warning("Reaping stale process %d (%s) on API port %d", pid, p.name(), port)
            p.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    if victims:
        _gone, alive = psutil.wait_procs(
            [psutil.Process(p) for p in set(victims) if psutil.pid_exists(p)], timeout=5
        )
        for p in alive:
            try:
                p.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass


async def _terminate_api() -> None:
    """Terminate the ACE-Step API subprocess (and its session group)."""
    global _api_process
    if _api_process is None or _api_process.returncode is not None:
        return
    logger.info("Stopping ACE-Step API server (pid=%d)...", _api_process.pid)
    try:
        os.killpg(_api_process.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        try:
            _api_process.terminate()
        except ProcessLookupError:
            pass
    try:
        await asyncio.wait_for(_api_process.wait(), timeout=15)
    except asyncio.TimeoutError:
        try:
            os.killpg(_api_process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            try:
                _api_process.kill()
            except ProcessLookupError:
                pass


async def _start_api_server(acestep_dir: Path, port: int) -> None:
    """Spawn ``python -m acestep.api_server`` with model selection via env.

    Model paths are resolved by ACE-Step from ``<project_root>/checkpoints``
    (hardcoded relative to the package source), so only model *names* are passed.
    """
    global _api_process, _output_task

    python_bin = acestep_dir / ".venv" / "bin" / "python"
    if not python_bin.exists():
        logger.error("ACE-Step venv python not found at %s", python_bin)
        return

    env = os.environ.copy()
    # The API server strips these on startup anyway; drop them so model
    # downloads (skipped when checkpoints exist) never route through a proxy.
    for var in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "all_proxy"):
        env.pop(var, None)

    env["VIRTUAL_ENV"] = str(acestep_dir / ".venv")
    env["PATH"] = f"{acestep_dir / '.venv' / 'bin'}:{env.get('PATH', '')}"
    env["TRITON_CACHE_DIR"] = str(acestep_dir / ".triton_cache")

    # --- model selection (env-only; there are no CLI args for these) ---
    env["ACESTEP_API_HOST"] = "127.0.0.1"  # internal; only this runner talks to it
    env["ACESTEP_API_PORT"] = str(port)
    env["ACESTEP_NO_INIT"] = "false"  # eager load so /health means "ready"
    env["ACESTEP_CONFIG_PATH"] = _model_name  # primary DiT, e.g. acestep-v15-turbo
    env["ACESTEP_INIT_LLM"] = "true"
    env.setdefault("ACESTEP_LM_MODEL_PATH", "acestep-5Hz-lm-0.6B")
    env.setdefault("ACESTEP_LM_BACKEND", "pt")
    env.setdefault("ACESTEP_DEVICE", "auto")
    env["ACESTEP_QUEUE_WORKERS"] = "1"
    if _should_disable_compile():
        env["ACESTEP_COMPILE_MODEL"] = "false"

    cmd = [str(python_bin), "-m", "acestep.api_server"]
    logger.info(
        "Starting ACE-Step API server: %s (port=%d, dit=%s, lm=%s/%s)",
        " ".join(cmd), port, _model_name,
        env["ACESTEP_LM_MODEL_PATH"], env["ACESTEP_LM_BACKEND"],
    )

    _api_process = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(acestep_dir),
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        start_new_session=True,  # own session so we can killpg the whole tree
    )

    async def _read_output():
        if _api_process and _api_process.stdout:
            while True:
                line = await _api_process.stdout.readline()
                if not line:
                    break
                logger.info("[acestep-api] %s", line.decode(errors="replace").rstrip())

    _output_task = asyncio.create_task(_read_output())

    await asyncio.sleep(2)
    if _api_process.returncode is not None:
        logger.error("ACE-Step API server exited immediately with code %d", _api_process.returncode)
    else:
        logger.info("ACE-Step API server process started (pid=%d)", _api_process.pid)


async def _wait_for_health(max_wait: float = 600) -> bool:
    """Poll the API server's /health until the DiT model reports initialized.

    Sets ``_llm_ready`` / ``_loaded_model`` as a side effect.
    """
    global _llm_ready, _loaded_model
    deadline = time.monotonic() + max_wait
    logged_up = False
    while time.monotonic() < deadline:
        if _api_process is None or _api_process.returncode is not None:
            logger.error("ACE-Step API server is not running while waiting for readiness")
            return False
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(f"{_api_base()}/health")
                if resp.status_code == 200:
                    data = resp.json().get("data") or {}
                    if not logged_up:
                        logger.info("ACE-Step API server is up; waiting for model init...")
                        logged_up = True
                    if data.get("models_initialized"):
                        _llm_ready = bool(data.get("llm_initialized"))
                        _loaded_model = data.get("loaded_model")
                        logger.info(
                            "ACE-Step model ready (dit=%s, llm_initialized=%s)",
                            _loaded_model, _llm_ready,
                        )
                        return True
        except (httpx.ConnectError, httpx.TimeoutException, httpx.ReadError):
            pass
        await asyncio.sleep(3)
    return False


async def _init_model():
    """Launch the API server (if needed) and wait for the model to load."""
    global _model_ready, _init_error, _init_permanently_failed

    async with _init_lock:
        if _model_ready:
            return

        acestep_dir = _find_acestep()
        if not acestep_dir:
            _init_error = "ACE-Step installation not found"
            _init_permanently_failed = True
            logger.error(_init_error)
            return

        if _api_process is None or _api_process.returncode is not None:
            _reap_port(_api_port)
            await _start_api_server(acestep_dir, _api_port)

        if _api_process is None:
            _init_error = "Failed to start ACE-Step API server"
            logger.error(_init_error)
            return

        if await _wait_for_health():
            _model_ready = True
            _init_error = None
            _init_permanently_failed = False
            logger.info("ACE-Step runner ready")
            return

        # Did not become ready: surface why, leave retryable via /restart-init.
        if _api_process is not None and _api_process.returncode is not None:
            _init_error = f"ACE-Step API server exited with code {_api_process.returncode}"
        else:
            _init_error = "ACE-Step model did not become ready in time"
        logger.error(_init_error)


async def _check_model_loaded() -> dict:
    if _api_process is None or _api_process.returncode is not None:
        return {"loaded": False, "details": "ACE-Step API server not running"}
    if not _model_ready:
        return {"loaded": False, "details": _init_error or "Model not yet initialized"}
    return {"loaded": True, "details": "Model loaded and ready"}


@app.get("/health")
async def health():
    api_alive = _api_process is not None and _api_process.returncode is None
    model_status = await _check_model_loaded()

    avg_time = None
    if _generation_times:
        avg_time = sum(_generation_times) / len(_generation_times)

    base = {
        "generations_completed": _generations_completed,
        "average_generation_time_seconds": avg_time,
        "current_generation": _current_generation_id,
        "lora_loaded": _current_lora_name,
        "api_port": _api_port,
        "loaded_model": _loaded_model,
        "llm_ready": _llm_ready,
    }

    if not api_alive:
        return JSONResponse(
            {
                "status": "stopped",
                "api_alive": False,
                "model_loaded": False,
                "returncode": _api_process.returncode if _api_process else None,
                "init_error": _init_error,
                **base,
            },
            status_code=503,
        )

    if not model_status["loaded"]:
        if _init_permanently_failed:
            return JSONResponse(
                {
                    "status": "failed",
                    "api_alive": True,
                    "model_loaded": False,
                    "init_error": _init_error or "Initialization failed. Manual restart required.",
                    "permanently_failed": True,
                    **base,
                },
                status_code=503,
            )
        return JSONResponse(
            {
                "status": "initializing",
                "api_alive": True,
                "model_loaded": False,
                "init_error": _init_error,
                **base,
            },
            status_code=503,
        )

    return {
        "status": "ok",
        "api_alive": True,
        "model_loaded": True,
        **base,
    }


@app.post("/init")
async def trigger_init():
    """Manually trigger model initialization (useful after a failed auto-init)."""
    global _init_task
    if _model_ready:
        return {"status": "already_initialized"}
    if _init_task is None or _init_task.done():
        _init_task = asyncio.create_task(_init_model())
    return {"status": "init_started"}


@app.post("/restart-init")
async def restart_init():
    """Reset failure state and re-attempt initialization."""
    global _model_ready, _init_error, _init_permanently_failed, _init_task
    if _model_ready:
        return {"status": "already_initialized"}
    _init_error = None
    _init_permanently_failed = False
    if _init_task is None or _init_task.done():
        _init_task = asyncio.create_task(_init_model())
    return {"status": "init_started"}


def _detect_bpm_and_key(audio_path: str) -> tuple[Optional[float], Optional[str]]:
    """Detect BPM and musical key from an audio file using librosa.

    Returns (bpm, key), or (None, None) if detection fails or librosa is absent.
    """
    if not _has_librosa or librosa is None:
        logger.warning("librosa not available for BPM/key detection")
        return None, None

    try:
        y, sr = librosa.load(audio_path, duration=120)  # Load first 2 minutes
        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        bpm = float(tempo)

        chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
        key_estimate = librosa.key.chroma_key_to_notes(librosa.key.key_to_degrees(chroma))
        if key_estimate and len(key_estimate) > 0:
            detected_key = key_estimate[0] if isinstance(key_estimate, list) else str(key_estimate)
            key = detected_key
        else:
            key = None

        logger.info("Detected BPM: %.2f, Key: %s", bpm, key)
        return bpm, key
    except Exception as e:
        logger.warning("BPM/key detection failed: %s", e)
        return None, None


def _build_release_payload(data: dict) -> dict:
    """Map Stack's /generate body to ACE-Step's GenerateMusicRequest JSON.

    Uses ACE-Step's request aliases: caption->prompt, duration->audio_duration,
    language->vocal_language, key->key_scale.
    """
    caption = data.get("caption", "") or ""
    lyrics = data.get("lyrics", "") or ""

    # Lyrics preprocessing (skip for instrumental markers).
    if lyrics and lyrics.strip().lower() not in _INSTRUMENTAL_MARKERS:
        if _has_lyrics_normalizer and normalize_lyrics:
            try:
                lyrics = normalize_lyrics(lyrics)
            except Exception as e:
                logger.warning("Lyrics normalization failed: %s, using original", e)
    if lyrics.strip().lower() in _INSTRUMENTAL_MARKERS:
        lyrics = "[instrumental]"  # canonical marker ACE-Step recognizes

    duration = data.get("duration", -1)
    inference_steps = data.get("inference_steps", 8)
    guidance_scale = data.get("guidance_scale", 7.0)
    language = data.get("language", "en") or "en"
    batch_size = data.get("batch_size", 1) or 1

    # Optional BPM/key auto-detection from a reference clip.
    reference_audio = data.get("reference_audio", "") or ""
    bpm = data.get("bpm")
    key = data.get("key", "") or ""
    if reference_audio and (data.get("auto_detect_bpm") or data.get("auto_detect_key")):
        ref = Path(reference_audio)
        if ref.exists():
            det_bpm, det_key = _detect_bpm_and_key(str(ref))
            if det_bpm and data.get("auto_detect_bpm"):
                bpm = round(det_bpm)
            if det_key and data.get("auto_detect_key"):
                key = det_key

    payload: dict = {
        "caption": caption,                 # alias -> prompt
        "lyrics": lyrics,
        "model": _model_name,               # alias -> model (DiT)
        "task_type": "text2music",
        "audio_format": _ACE_OUTPUT_FORMAT,  # WAV (soundfile); transcoded to mp3 below
        "inference_steps": int(inference_steps),
        "guidance_scale": float(guidance_scale),
        "vocal_language": language,         # alias -> vocal_language
        "batch_size": int(batch_size),
        "lm_model_path": os.environ.get("ACESTEP_LM_MODEL_PATH", "acestep-5Hz-lm-0.6B"),
        "lm_backend": os.environ.get("ACESTEP_LM_BACKEND", "pt"),
        # Only use the 5Hz LM / chain-of-thought when the LM actually loaded.
        "thinking": bool(data.get("thinking", False)) and _llm_ready,
        "use_cot_caption": _llm_ready,
        "use_cot_language": _llm_ready,
    }

    if isinstance(duration, (int, float)) and duration > 0:
        payload["duration"] = float(duration)  # alias -> audio_duration
    if bpm:
        try:
            payload["bpm"] = int(bpm)
        except (TypeError, ValueError):
            pass
    if key:
        payload["key"] = key                # alias -> key_scale
    time_sig = data.get("time_signature", "") or ""
    if time_sig:
        payload["time_signature"] = time_sig
    neg = data.get("negative_prompt", "") or ""
    if neg and neg != "NO USER INPUT":
        payload["lm_negative_prompt"] = neg   # the only negative-prompt field
    if reference_audio:
        payload["reference_audio_path"] = reference_audio

    return payload


async def _release_task(payload: dict) -> str:
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(f"{_api_base()}/release_task", json=payload)
        resp.raise_for_status()
        body = resp.json()
        task_id = (body.get("data") or {}).get("task_id")
        if not task_id:
            raise RuntimeError(f"release_task returned no task_id: {body}")
        return task_id


async def _poll_result(task_id: str, deadline: float) -> list[str]:
    """Poll /query_result until the task succeeds; return absolute audio paths.

    Raises RuntimeError on failure, asyncio.TimeoutError on deadline.
    """
    async with httpx.AsyncClient(timeout=30) as client:
        while time.monotonic() < deadline:
            resp = await client.post(
                f"{_api_base()}/query_result", json={"task_id_list": [task_id]}
            )
            resp.raise_for_status()
            data = resp.json().get("data") or []
            if data:
                item = data[0]
                status = item.get("status")
                if status == 1:  # success
                    results = json.loads(item.get("result") or "[]")
                    files = [r["file"] for r in results if isinstance(r, dict) and r.get("file")]
                    if not files:
                        raise RuntimeError("task succeeded but produced no audio files")
                    return files
                if status == 2:  # failed/timeout
                    detail = item.get("progress_text") or ""
                    try:
                        results = json.loads(item.get("result") or "[]")
                        if results and isinstance(results[0], dict) and results[0].get("error"):
                            detail = results[0]["error"]
                    except (json.JSONDecodeError, IndexError, TypeError):
                        pass
                    raise RuntimeError(f"generation failed: {detail or 'unknown error'}")
            await asyncio.sleep(3)
    raise asyncio.TimeoutError()


def _resolve_local_path(file_field: str) -> Optional[str]:
    """ACE-Step returns audio as a ``/v1/audio?path=<urlencoded>`` URL.

    Extract the on-disk path (the server runs on this same host). Falls back to
    treating the field as a bare path for forward compatibility.
    """
    if not file_field:
        return None
    if "?path=" in file_field or file_field.startswith("/v1/audio"):
        values = parse_qs(urlparse(file_field).query).get("path")
        return values[0] if values else None
    return file_field


async def _download_audio(file_field: str) -> str:
    """Fallback: fetch audio bytes via the API server and save to a temp file
    (used only if the on-disk path isn't directly readable)."""
    url = file_field if file_field.startswith("http") else f"{_api_base()}{file_field}"
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.get(url)
        resp.raise_for_status()
    tmp = Path(tempfile.gettempdir()) / f"acestep_{uuid.uuid4().hex}.wav"
    tmp.write_bytes(resp.content)
    return str(tmp)


async def _transcode_to_mp3(src_path: str, bitrate: str) -> str:
    """Transcode a rendered WAV to MP3 via system ffmpeg (libmp3lame)."""
    bitrate = (bitrate or "320k").strip()
    if bitrate.isdigit():
        bitrate = f"{bitrate}k"
    if not bitrate.lower().endswith("k"):
        bitrate = "320k"

    out = str(Path(src_path).with_suffix(".mp3"))
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error", "-i", src_path,
        "-codec:a", "libmp3lame", "-b:a", bitrate, out,
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    _stdout, stderr = await proc.communicate()
    if proc.returncode != 0 or not Path(out).exists():
        raise RuntimeError(
            f"ffmpeg transcode failed (rc={proc.returncode}): "
            f"{stderr.decode(errors='replace')[:300]}"
        )
    return out


async def _resolve_and_transcode(file_fields: list[str], bitrate: str) -> list[str]:
    """Turn ACE-Step result file fields into local MP3 paths Stack can copy."""
    mp3_files: list[str] = []
    for field in file_fields:
        local = _resolve_local_path(field)
        if not local or not os.path.exists(local):
            local = await _download_audio(field)
        mp3_files.append(await _transcode_to_mp3(local, bitrate))
    return mp3_files


def _lora_dir_for(name: str) -> Optional[Path]:
    """Resolve a LoRA adapter directory under the ACE-Step loras/ folder."""
    acestep_dir = _find_acestep()
    if not acestep_dir:
        return None
    d = acestep_dir / "loras" / name
    return d if d.is_dir() else None


async def _lora_call(path: str, payload: dict | None = None) -> tuple[bool, str]:
    """POST to one of ACE-Step's /v1/lora/* endpoints; return (ok, message)."""
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(f"{_api_base()}{path}", json=payload or {})
    try:
        body = resp.json()
    except ValueError:
        return resp.status_code == 200, resp.text[:200]
    if isinstance(body, dict):
        msg = str(body.get("data") if body.get("data") is not None else body.get("error"))
        ok = resp.status_code == 200 and body.get("error") is None and not msg.strip().startswith("❌")
    else:
        msg, ok = str(body), resp.status_code == 200
    return ok, msg


async def _ensure_lora(lora_name: str, lora_strength: float) -> None:
    """Reconcile the globally-loaded LoRA adapter to the requested one.

    LoRA is global model state on the single-worker queue, so callers must hold
    ``_generation_lock``. Raises RuntimeError if a requested adapter is missing
    or fails to load (so the generation fails loudly rather than silently
    producing base-model output).
    """
    global _current_lora_name
    requested = (lora_name or "").strip()

    if not requested:
        if _current_lora_name:
            await _lora_call("/v1/lora/unload")
            _current_lora_name = None
        return

    if requested == _current_lora_name:
        await _lora_call("/v1/lora/scale", {"scale": float(lora_strength)})
        return

    lora_path = _lora_dir_for(requested)
    if lora_path is None:
        raise RuntimeError(f"LoRA '{requested}' not found in loras directory")

    if _current_lora_name:
        await _lora_call("/v1/lora/unload")
        _current_lora_name = None

    ok, msg = await _lora_call(
        "/v1/lora/load", {"lora_path": str(lora_path), "adapter_name": requested}
    )
    if not ok:
        raise RuntimeError(f"LoRA '{requested}' failed to load: {msg}")
    await _lora_call("/v1/lora/scale", {"scale": float(lora_strength)})
    await _lora_call("/v1/lora/toggle", {"use_lora": True})
    _current_lora_name = requested
    logger.info("LoRA active: %s (scale=%.2f)", requested, lora_strength)


@app.post("/generate")
async def generate(data: dict):
    """Generate music via ACE-Step's REST API.

    Submits a job to /release_task, polls /query_result to completion, and
    returns the absolute on-disk path(s) of the rendered audio under "files"
    (Stack copies files[0] out of the ACE-Step temp dir).
    """
    global _current_generation_id, _generations_completed, _generation_times, _current_lora_name

    if not _model_ready:
        return JSONResponse(
            {"status": "error", "detail": _init_error or "Model not initialized"},
            status_code=503,
        )

    # Serialize generations (the API queue is single-worker anyway). LoRA state
    # is global to the worker, so reconcile it inside the same lock.
    async with _generation_lock:
        generation_id = str(uuid.uuid4())
        _current_generation_id = generation_id

        try:
            await _ensure_lora(
                data.get("lora_name", "") or "",
                float(data.get("lora_strength", 1.0) or 1.0),
            )
        except Exception as e:
            _current_generation_id = None
            logger.error("LoRA setup failed: %s", e)
            return JSONResponse({"status": "error", "detail": str(e)}, status_code=400)

        try:
            payload = _build_release_payload(data)
        except Exception as e:
            _current_generation_id = None
            logger.error("Failed to build generation request: %s", e)
            return JSONResponse({"status": "error", "detail": str(e)}, status_code=400)

        start_time = time.monotonic()
        # Leave headroom under Stack's 600s client timeout.
        deadline = start_time + 580

        try:
            task_id = await _release_task(payload)
            logger.info("ACE-Step task submitted (task_id=%s, gen_id=%s)", task_id, generation_id)
            raw_files = await _poll_result(task_id, deadline)
            files = await _resolve_and_transcode(raw_files, data.get("bitrate", "320k"))
            if not files:
                raise RuntimeError("generation produced no audio files")

            elapsed = time.monotonic() - start_time
            _generations_completed += 1
            _generation_times.append(elapsed)
            if len(_generation_times) > 100:
                _generation_times.pop(0)

            return {
                "status": "completed",
                "files": files,
                "generation_id": generation_id,
                "generation_time_seconds": round(elapsed, 2),
            }

        except asyncio.TimeoutError:
            logger.error("Generation timed out for %s", generation_id)
            return JSONResponse(
                {"status": "error", "detail": "Generation timed out"}, status_code=504
            )
        except httpx.HTTPStatusError as e:
            detail = e.response.text[:300] if e.response is not None else str(e)
            logger.error("ACE-Step API error for %s: %s", generation_id, detail)
            return JSONResponse({"status": "error", "detail": detail}, status_code=502)
        except Exception as e:
            logger.error("Generation failed for %s: %s", generation_id, e)
            return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)
        finally:
            _current_generation_id = None


def main():
    global _api_port, _api_host, _model_name

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8012)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--model", default="acestep-v15-turbo")
    args = parser.parse_args()

    _model_name = args.model
    # Internal port for the ACE-Step API server; distinct from this runner's port.
    _api_port = int(os.environ.get("ACESTEP_API_PORT") or (args.port + 50))
    _api_host = "127.0.0.1"

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s"
    )
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
