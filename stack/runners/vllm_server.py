"""vLLM server runner for Stack.

Launches vLLM as a managed subprocess, serving the configured model.
Also starts an LLM proxy on port 8000 with thinking/fast mode routing,
maintaining the same API surface as the previous Docker setup.

The runner exposes a health endpoint for Stack's supervisor.
"""

import argparse
import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse

logger = logging.getLogger("vllm_runner")

_vllm_process: asyncio.subprocess.Process | None = None
_proxy_process: asyncio.subprocess.Process | None = None
_vllm_output_task: asyncio.Task | None = None
_proxy_output_task: asyncio.Task | None = None
_bg_init_task: asyncio.Task | None = None
_vllm_port: int = 8888
_vllm_host: str = "0.0.0.0"
_proxy_port: int = 8000
_model_ready: bool = False
_init_error: str | None = None


def _chat_template_path() -> str:
    template = Path(__file__).resolve().parent.parent / "templates" / "qwen3.5-chat-template.jinja"
    if template.exists():
        return str(template)
    logger.warning("Chat template not found at %s, falling back to model default", template)
    return None


def _patch_tokenizer_config(model: str) -> None:
    """Patch tokenizer_config.json to remove incompatible tokenizer_class values.

    Some models (e.g. Intel/Qwen3.5-122B-A10B-int4-AutoRound) ship with
    ``tokenizer_class: TokenizersBackend`` which is a Transformers 5 class
    that crashes vLLM.  This function removes the field when present.
    """
    # Resolve model path from the HuggingFace cache.
    hf_cache = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
    hub_cache = hf_cache / "hub"

    # model is like "Intel/Qwen3.5-122B-A10B-int4-AutoRound"
    model_slug = model.replace("/", "--")
    model_dir = hub_cache / f"models--{model_slug}"

    # Find the snapshot hash from refs/main
    refs_main = model_dir / "refs" / "main"
    if not refs_main.exists():
        logger.debug("No HF cache refs/main for %s, skipping tokenizer patch", model)
        return

    snapshot_hash = refs_main.read_text().strip()
    snapshot_dir = model_dir / "snapshots" / snapshot_hash
    config_path = snapshot_dir / "tokenizer_config.json"

    if not config_path.exists():
        logger.debug("No tokenizer_config.json at %s, skipping patch", config_path)
        return

    try:
        raw = config_path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Could not read %s: %s", config_path, exc)
        return

    tokenizer_class = data.get("tokenizer_class")
    if tokenizer_class == "TokenizersBackend":
        del data["tokenizer_class"]
        config_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        logger.info(
            "Patched %s: removed tokenizer_class=TokenizersBackend",
            config_path,
        )
    else:
        logger.debug(
            "tokenizer_class=%s in %s, no patch needed",
            tokenizer_class,
            config_path,
        )


async def _start_vllm(
    model: str,
    port: int,
    host: str,
    max_model_len: int = 131072,
    gpu_memory_utilization: float = 0.62,
):
    global _vllm_process, _vllm_port, _vllm_host
    _vllm_port = port
    _vllm_host = host

    # Patch tokenizer before launching vLLM
    _patch_tokenizer_config(model)

    import sys
    python_bin = sys.executable

    # Configurable flags (env vars with sensible defaults)
    max_num_batched_tokens = os.environ.get("VLLM_MAX_NUM_BATCHED_TOKENS", "16384")
    max_num_seqs = os.environ.get("VLLM_MAX_NUM_SEQS", "8")
    block_size = os.environ.get("VLLM_BLOCK_SIZE", "16")
    load_format = os.environ.get("VLLM_LOAD_FORMAT", "fastsafetensors")
    tensor_parallel = os.environ.get("VLLM_TENSOR_PARALLEL", "1")
    override_gen_config = os.environ.get(
        "VLLM_OVERRIDE_GENERATION_CONFIG",
        '{"max_new_tokens": 131072}',
    )

    cmd = [
        python_bin, "-m", "vllm.entrypoints.openai.api_server",
        "--model", model,
        "--max-model-len", str(max_model_len),
        "--gpu-memory-utilization", str(gpu_memory_utilization),
        "--port", str(port),
        "--host", host,
        "--load-format", load_format,
        "--enable-prefix-caching",
        "--enable-auto-tool-choice",
        "--tool-call-parser", "qwen3_coder",
        "--reasoning-parser", "qwen3",
        "--max-num-batched-tokens", max_num_batched_tokens,
        "--max-num-seqs", max_num_seqs,
        "--trust-remote-code",
        "-tp", tensor_parallel,
        "--override-generation-config", override_gen_config,
        "--enable-chunked-prefill",
        "--block-size", block_size,
    ]

    template = _chat_template_path()
    if template:
        cmd.extend(["--chat-template", template])

    env = os.environ.copy()
    env["VLLM_MARLIN_USE_ATOMIC_ADD"] = "1"
    env["NCCL_IGNORE_CPU_AFFINITY"] = "1"

    logger.info("Starting vLLM: %s", " ".join(cmd))

    _vllm_process = await asyncio.create_subprocess_exec(
        *cmd,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )

    async def _read_output():
        if _vllm_process.stdout:
            while True:
                line = await _vllm_process.stdout.readline()
                if not line:
                    break
                text = line.decode(errors="replace").rstrip()
                logger.info("[vllm] %s", text)

    global _vllm_output_task
    _vllm_output_task = asyncio.create_task(_read_output())

    await asyncio.sleep(3)
    if _vllm_process.returncode is not None:
        _init_error = f"vLLM exited with code {_vllm_process.returncode}"
        logger.error(_init_error)
    else:
        logger.info("vLLM process started (pid=%d)", _vllm_process.pid)


async def _start_proxy():
    """Start the LLM proxy on port 8000 for thinking/fast mode routing."""
    global _proxy_process

    import sys
    python_bin = sys.executable

    env = os.environ.copy()
    env["VLLM_BASE_URL"] = f"http://127.0.0.1:{_vllm_port}"
    env["LLM_PROXY_PORT"] = str(_proxy_port)

    cmd = [python_bin, "-m", "stack.server.api.llm_proxy"]
    logger.info("Starting LLM proxy on port %d -> %s", _proxy_port, env["VLLM_BASE_URL"])

    _proxy_process = await asyncio.create_subprocess_exec(
        *cmd,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )

    async def _read_proxy_output():
        if _proxy_process.stdout:
            while True:
                line = await _proxy_process.stdout.readline()
                if not line:
                    break
                text = line.decode(errors="replace").rstrip()
                logger.info("[proxy] %s", text)

    global _proxy_output_task
    _proxy_output_task = asyncio.create_task(_read_proxy_output())
    await asyncio.sleep(2)

    if _proxy_process.returncode is not None:
        logger.error("LLM proxy exited with code %d", _proxy_process.returncode)
    else:
        logger.info("LLM proxy started (pid=%d)", _proxy_process.pid)


async def _wait_for_vllm(max_wait: float = 300) -> bool:
    """Poll vLLM's /v1/models endpoint until it responds or timeout."""
    import socket
    candidates = ["127.0.0.1", _vllm_host]
    try:
        hostname = socket.gethostname()
        ts_ip = socket.gethostbyname(hostname)
        if ts_ip not in candidates:
            candidates.append(ts_ip)
    except (socket.gaierror, OSError):
        pass

    import time
    deadline = time.monotonic() + max_wait
    while time.monotonic() < deadline:
        if _vllm_process is None or _vllm_process.returncode is not None:
            return False
        for addr in candidates:
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    resp = await client.get(f"http://{addr}:{_vllm_port}/v1/models")
                    if resp.status_code == 200:
                        return True
            except (httpx.ConnectError, httpx.TimeoutException):
                pass
        await asyncio.sleep(5)
    return False


async def _background_init() -> None:
    """Background task: start vLLM, wait for readiness, then start proxy."""
    global _model_ready, _init_error, _proxy_port

    model = os.environ.get("VLLM_MODEL", "Intel/Qwen3.5-122B-A10B-int4-AutoRound")
    port = int(os.environ.get("VLLM_PORT", "8888"))
    host = os.environ.get("VLLM_HOST", "0.0.0.0")
    max_model_len = int(os.environ.get("VLLM_MAX_MODEL_LEN", "131072"))
    gpu_mem = float(os.environ.get("VLLM_GPU_MEMORY_UTILIZATION", "0.62"))
    _proxy_port = int(os.environ.get("LLM_PROXY_PORT", "8000"))

    await _start_vllm(model, port, host, max_model_len, gpu_mem)

    logger.info("Waiting for vLLM to become ready...")
    if await _wait_for_vllm():
        _model_ready = True
        _init_error = None
        logger.info("vLLM is ready")

        await _start_proxy()
        logger.info("vLLM + proxy fully initialized")
    else:
        _init_error = "vLLM did not become ready in time"
        logger.error(_init_error)


@asynccontextmanager
async def lifespan(app):
    # Startup: launch init in the background so the server is immediately responsive.
    global _bg_init_task
    _bg_init_task = asyncio.create_task(_background_init())
    yield
    # Shutdown: cancel background tasks.
    for task in (_bg_init_task, _vllm_output_task, _proxy_output_task):
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    # Shutdown: tear down child processes.
    if _proxy_process and _proxy_process.returncode is None:
        logger.info("Stopping LLM proxy...")
        _proxy_process.terminate()
        try:
            await asyncio.wait_for(_proxy_process.wait(), timeout=10)
        except asyncio.TimeoutError:
            _proxy_process.kill()

    if _vllm_process and _vllm_process.returncode is None:
        logger.info("Stopping vLLM process...")
        _vllm_process.terminate()
        try:
            await asyncio.wait_for(_vllm_process.wait(), timeout=30)
        except asyncio.TimeoutError:
            _vllm_process.kill()


app = FastAPI(title="vLLM Runner", lifespan=lifespan)


@app.get("/health")
async def health():
    if _vllm_process is None or _vllm_process.returncode is not None:
        return JSONResponse(
            {
                "status": "stopped",
                "model_loaded": False,
                "returncode": _vllm_process.returncode if _vllm_process else None,
                "init_error": _init_error,
            },
            status_code=503,
        )

    if not _model_ready:
        return JSONResponse(
            {
                "status": "initializing",
                "model_loaded": False,
                "init_error": _init_error,
            },
            status_code=503,
        )

    return {
        "status": "ok",
        "model_loaded": True,
        "vllm_port": _vllm_port,
        "proxy_port": _proxy_port,
    }


@app.post("/init")
async def trigger_init():
    if _model_ready:
        return {"status": "already_initialized"}
    return {"status": "initializing", "note": "vLLM auto-initializes on startup"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8004)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--model", default="Intel/Qwen3.5-122B-A10B-int4-AutoRound")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
