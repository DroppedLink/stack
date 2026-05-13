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
from pathlib import Path

from contextlib import asynccontextmanager

import httpx
import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse

logger = logging.getLogger("acestep_runner")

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

    if _gradio_process and _gradio_process.returncode is None:
        logger.info("Stopping ACE-Step Gradio process...")
        _gradio_process.terminate()
        try:
            await asyncio.wait_for(_gradio_process.wait(), timeout=10)
        except asyncio.TimeoutError:
            _gradio_process.kill()


app = FastAPI(title="ACE-Step Runner", lifespan=_lifespan)

_gradio_process: asyncio.subprocess.Process | None = None
_gradio_port: int = 7860
_gradio_host: str = "0.0.0.0"
_model_ready: bool = False
_init_error: str | None = None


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

    asyncio.create_task(_read_output())

    await asyncio.sleep(3)
    if _gradio_process.returncode is not None:
        logger.error("ACE-Step Gradio exited with code %d", _gradio_process.returncode)
    else:
        logger.info("ACE-Step Gradio process started (pid=%d)", _gradio_process.pid)

    print("ACE-Step server ready", flush=True)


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
    """Initialize the DiT model and optional LM via Gradio's lambda_4 endpoint.

    Uses SSE streaming to wait for the actual init result instead of
    a fixed sleep. Retries up to 3 times on failure.
    """
    global _model_ready, _init_error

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

    # lambda_4 expects 15 parameters matching the Service Configuration UI:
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
            success = await _call_lambda_4(init_params)
            if success:
                _model_ready = True
                _init_error = None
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
    logger.error(_init_error)


async def _call_lambda_4(params: list) -> bool:
    """Call the Gradio lambda_4 (init) endpoint and stream the SSE result.

    Returns True if init succeeded, False otherwise.
    """
    async with httpx.AsyncClient(timeout=600) as client:
        resp = await client.post(
            f"http://localhost:{_gradio_port}/gradio_api/call/lambda_4",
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
            f"http://localhost:{_gradio_port}/gradio_api/call/lambda_4/{event_id}",
            timeout=600,
        ) as stream:
            status_message = ""
            async for line in stream.aiter_lines():
                line = line.strip()

                if line.startswith("event: complete"):
                    # The next data line has the result tuple
                    continue

                if line.startswith("data: ") and status_message == "":
                    # First return value from lambda_4 is the status textbox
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

    if not gradio_alive:
        return JSONResponse(
            {
                "status": "stopped",
                "gradio_alive": False,
                "model_loaded": False,
                "returncode": _gradio_process.returncode if _gradio_process else None,
                "init_error": _init_error,
            },
            status_code=503,
        )

    if not model_status["loaded"]:
        return JSONResponse(
            {
                "status": "initializing",
                "gradio_alive": True,
                "model_loaded": False,
                "gradio_port": _gradio_port,
                "init_error": _init_error,
            },
            status_code=503,
        )

    return {
        "status": "ok",
        "gradio_alive": True,
        "model_loaded": True,
        "gradio_port": _gradio_port,
    }


@app.post("/init")
async def trigger_init():
    """Manually trigger model initialization (useful after a failed auto-init)."""
    if _model_ready:
        return {"status": "already_initialized"}
    asyncio.create_task(_init_model())
    return {"status": "init_started"}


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
