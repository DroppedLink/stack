"""Diffusers image generation runner.

Standalone FastAPI server that loads a Diffusers pipeline from a model path
and serves text-to-image generation requests. Auto-detects pipeline type
from model_index.json and uses appropriate defaults.

Usage:
    python -m stack.runners.diffusers_server --port 8005 --model-path /path/to/model
"""

import argparse
import asyncio
import json
import logging
import platform
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

logger = logging.getLogger("diffusers_runner")

# ---------------------------------------------------------------------------
# Generation tracking (same pattern as acestep_server.py)
# ---------------------------------------------------------------------------
_pipeline = None
_pipeline_type: str = ""
_model_path: str = ""
_model_ready: bool = False
_init_error: Optional[str] = None
_current_generation_id: Optional[str] = None
_generations_completed: int = 0
_generation_times: list[float] = []  # last 100
_current_lora_name: Optional[str] = None
_generation_lock = asyncio.Lock()

# Default generation params per pipeline type
_PIPELINE_DEFAULTS: dict[str, dict] = {
    "FluxPipeline": {"guidance_scale": 3.5, "steps": 28},
    "Flux2KleinPipeline": {"guidance_scale": 3.5, "steps": 8},
    "StableDiffusionXLPipeline": {"guidance_scale": 7.5, "steps": 30},
    "StableDiffusionPipeline": {"guidance_scale": 7.5, "steps": 30},
    # ERNIE-Image-Turbo is DMD-distilled: 8 steps, no CFG (guidance 1.0).
    "ErnieImagePipeline": {"guidance_scale": 1.0, "steps": 8},
}
_GENERIC_DEFAULTS = {"guidance_scale": 7.5, "steps": 28}


def _detect_pipeline_type(model_path: str) -> str:
    """Read model_index.json to determine the Diffusers pipeline class."""
    index_path = Path(model_path) / "model_index.json"
    if not index_path.exists():
        logger.warning("model_index.json not found at %s, using generic defaults", model_path)
        return "Unknown"
    try:
        with open(index_path, "r") as f:
            index = json.load(f)
        class_name = index.get("_class_name", "Unknown")
        logger.info("Detected pipeline type: %s", class_name)
        return class_name
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("Failed to read model_index.json: %s, using generic defaults", e)
        return "Unknown"


def _get_defaults(pipeline_type: str) -> dict:
    """Return default generation parameters for the detected pipeline type."""
    return _PIPELINE_DEFAULTS.get(pipeline_type, _GENERIC_DEFAULTS)


def _select_dtype() -> str:
    """Select torch dtype based on platform: float16 for CUDA, bfloat16 for ARM/CPU."""
    machine = platform.machine().lower()
    if "aarch64" in machine or "arm" in machine:
        return "bfloat16"
    return "float16"


# ---------------------------------------------------------------------------
# Synchronous generation (runs in thread executor)
# ---------------------------------------------------------------------------

def _generate_sync(
    prompt: str,
    negative_prompt: str,
    width: int,
    height: int,
    num_inference_steps: int,
    guidance_scale: float,
    seed: Optional[int],
    num_images: int,
    output_format: str,
) -> list[str]:
    """Run Diffusers pipeline inference synchronously. Returns list of saved file paths."""
    import torch

    generator = None
    actual_seed = seed
    if seed is not None:
        generator = torch.Generator(device="cpu").manual_seed(seed)
    else:
        # Generate a random seed for reproducibility reporting
        actual_seed = torch.Generator(device="cpu").seed()
        generator = torch.Generator(device="cpu").manual_seed(actual_seed)

    # Store actual_seed back for the caller via a side channel
    _generate_sync._last_seed = actual_seed  # type: ignore[attr-defined]

    logger.info(
        "Generating: prompt=%r  size=%dx%d  steps=%d  cfg=%.1f  seed=%d  num=%d",
        prompt[:80], width, height, num_inference_steps, guidance_scale, actual_seed, num_images,
    )

    kwargs = {
        "prompt": prompt,
        "width": width,
        "height": height,
        "num_inference_steps": num_inference_steps,
        "guidance_scale": guidance_scale,
        "generator": generator,
        "num_images_per_prompt": num_images,
    }

    # Negative prompt not supported by all pipelines (e.g. Flux)
    if negative_prompt and _pipeline_type not in ("FluxPipeline",):
        kwargs["negative_prompt"] = negative_prompt

    # ERNIE is loaded without its prompt-enhancer (to save ~7GB), so the
    # per-call PE pass must be disabled.
    if _pipeline_type == "ErnieImagePipeline":
        kwargs["use_pe"] = False

    result = _pipeline(**kwargs)

    # Save images
    images = result.images
    file_paths = []
    gen_uuid = str(uuid.uuid4())[:8]

    for i, img in enumerate(images):
        if output_format.lower() == "jpeg" or output_format.lower() == "jpg":
            img = img.convert("RGB")
            ext = "jpg"
        elif output_format.lower() == "webp":
            ext = "webp"
        else:
            ext = "png"

        path = f"/tmp/stack_image_{gen_uuid}_{i}.{ext}"
        img.save(path, format=output_format.upper() if output_format.lower() != "jpg" else "JPEG")
        file_paths.append(path)

    logger.info("Generated %d image(s) in %.1fs", len(file_paths), 0)  # time tracked outside
    return file_paths


# ---------------------------------------------------------------------------
# FastAPI lifespan — loads pipeline on startup
# ---------------------------------------------------------------------------

@asynccontextmanager
async def _lifespan(app):
    global _pipeline, _pipeline_type, _model_path, _model_ready, _init_error

    model_path = app.state.model_path

    if not model_path:
        _init_error = "No model path provided"
        logger.error(_init_error)
        yield
        return

    _model_path = model_path

    if not Path(model_path).exists():
        _init_error = f"Model path does not exist: {model_path}"
        logger.error(_init_error)
        yield
        return

    # Detect pipeline type before loading
    _pipeline_type = _detect_pipeline_type(model_path)

    try:
        import torch
        from diffusers import DiffusionPipeline

        dtype_str = _select_dtype()
        dtype = torch.float16 if dtype_str == "float16" else torch.bfloat16
        logger.info("Loading Diffusers pipeline from %s (dtype=%s, type=%s)", model_path, dtype_str, _pipeline_type)

        load_kwargs = {"torch_dtype": dtype}
        if _pipeline_type == "ErnieImagePipeline":
            # Skip the ~7GB prompt-enhancer LLM so ERNIE fits alongside the
            # 122B; generation runs with use_pe=False. (Verified ~24GB resident.)
            load_kwargs["pe"] = None
            load_kwargs["pe_tokenizer"] = None

        loop = asyncio.get_event_loop()
        _pipeline = await loop.run_in_executor(
            None,
            lambda: DiffusionPipeline.from_pretrained(model_path, **load_kwargs),
        )

        # Move to GPU if available
        if torch.cuda.is_available():
            _pipeline = _pipeline.to("cuda")
            logger.info("Pipeline moved to CUDA")

        _model_ready = True
        _init_error = None
        logger.info("Diffusers pipeline loaded successfully (type=%s)", _pipeline_type)

    except Exception as e:
        _init_error = f"Failed to load pipeline: {e}"
        _model_ready = False
        logger.error("Pipeline loading failed: %s", e, exc_info=True)

    yield


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class GenerateRequest(BaseModel):
    prompt: str
    negative_prompt: str = ""
    width: int = 1024
    height: int = 1024
    num_inference_steps: int = 0  # 0 means use pipeline default
    guidance_scale: float = 0.0   # 0.0 means use pipeline default
    seed: Optional[int] = None
    num_images: int = 1
    lora_name: str = ""
    lora_strength: float = 1.0
    output_format: str = "png"
    scheduler: str = ""


class LoadLoraRequest(BaseModel):
    lora_name: str
    lora_strength: float = 1.0


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

app = FastAPI(title="Diffusers Runner", lifespan=_lifespan)


@app.get("/health")
async def health():
    avg_time = None
    if _generation_times:
        avg_time = sum(_generation_times) / len(_generation_times)

    if not _model_ready:
        status = "error" if _init_error else "loading"
        return JSONResponse(
            {
                "status": status,
                "model_loaded": False,
                "pipeline_type": _pipeline_type,
                "model_path": _model_path,
                "generations_completed": _generations_completed,
                "average_generation_time_seconds": avg_time,
                "current_generation": _current_generation_id,
                "lora_loaded": _current_lora_name,
                "init_error": _init_error,
            },
            status_code=503,
        )

    return {
        "status": "ready",
        "model_loaded": True,
        "pipeline_type": _pipeline_type,
        "model_path": _model_path,
        "generations_completed": _generations_completed,
        "average_generation_time_seconds": avg_time,
        "current_generation": _current_generation_id,
        "lora_loaded": _current_lora_name,
    }


@app.post("/generate")
async def generate(request: GenerateRequest):
    """Text-to-image generation endpoint."""
    global _current_generation_id, _generations_completed, _generation_times, _current_lora_name

    if not _model_ready or _pipeline is None:
        return JSONResponse(
            {"error": "Model not loaded", "detail": _init_error or "Pipeline not initialized"},
            status_code=503,
        )

    async with _generation_lock:
        generation_id = str(uuid.uuid4())
        _current_generation_id = generation_id

        # Resolve defaults
        defaults = _get_defaults(_pipeline_type)
        steps = request.num_inference_steps if request.num_inference_steps > 0 else defaults["steps"]
        cfg = request.guidance_scale if request.guidance_scale > 0.0 else defaults["guidance_scale"]

        # Handle LoRA loading if requested inline
        if request.lora_name:
            try:
                _pipeline.load_lora_weights(request.lora_name, adapter_weights=request.lora_strength)
                _current_lora_name = request.lora_name
                logger.info("LoRA loaded: %s (strength=%.2f)", request.lora_name, request.lora_strength)
            except Exception as e:
                logger.warning("Failed to load LoRA %s: %s", request.lora_name, e)

        # Swap scheduler if requested
        if request.scheduler:
            try:
                from diffusers import SchedulerMixin
                import diffusers
                scheduler_cls = getattr(diffusers, request.scheduler, None)
                if scheduler_cls and issubclass(scheduler_cls, SchedulerMixin):
                    _pipeline.scheduler = scheduler_cls.from_config(_pipeline.scheduler.config)
                    logger.info("Scheduler swapped to %s", request.scheduler)
                else:
                    logger.warning("Unknown scheduler: %s", request.scheduler)
            except Exception as e:
                logger.warning("Failed to swap scheduler to %s: %s", request.scheduler, e)

        start_time = time.monotonic()
        try:
            loop = asyncio.get_event_loop()
            file_paths = await loop.run_in_executor(
                None,
                _generate_sync,
                request.prompt,
                request.negative_prompt,
                request.width,
                request.height,
                steps,
                cfg,
                request.seed,
                request.num_images,
                request.output_format,
            )
            elapsed = time.monotonic() - start_time

            # Update tracking
            _generations_completed += 1
            _generation_times.append(elapsed)
            if len(_generation_times) > 100:
                _generation_times.pop(0)

            return {
                "files": file_paths,
                "seed": _generate_sync._last_seed if hasattr(_generate_sync, "_last_seed") else request.seed,
                "generation_time_seconds": round(elapsed, 2),
            }

        except asyncio.TimeoutError:
            return JSONResponse(
                {"error": "Generation timed out"},
                status_code=504,
            )
        except Exception as e:
            logger.error("Generation failed: %s", e, exc_info=True)
            return JSONResponse(
                {"error": "Generation failed", "detail": str(e)},
                status_code=500,
            )
        finally:
            _current_generation_id = None


@app.post("/load-lora")
async def load_lora(request: LoadLoraRequest):
    """Hot-swap LoRA weights. Send empty lora_name to unload."""
    global _current_lora_name

    if not _model_ready or _pipeline is None:
        return JSONResponse(
            {"error": "Model not loaded"},
            status_code=503,
        )

    try:
        if not request.lora_name:
            # Unload LoRA
            if _current_lora_name:
                try:
                    _pipeline.unload_lora_weights()
                    logger.info("LoRA unloaded: %s", _current_lora_name)
                except AttributeError:
                    # Older diffusers versions may not have unload_lora_weights
                    logger.warning("unload_lora_weights not available, skipping")
                _current_lora_name = None
            return {"status": "unloaded", "lora_loaded": None}

        _pipeline.load_lora_weights(request.lora_name, adapter_weights=request.lora_strength)
        _current_lora_name = request.lora_name
        logger.info("LoRA loaded: %s (strength=%.2f)", request.lora_name, request.lora_strength)
        return {"status": "loaded", "lora_loaded": request.lora_name}

    except Exception as e:
        logger.error("LoRA load failed: %s", e, exc_info=True)
        return JSONResponse(
            {"error": "LoRA load failed", "detail": str(e)},
            status_code=500,
        )


@app.get("/info")
async def info():
    """Return model info and defaults."""
    defaults = _get_defaults(_pipeline_type)
    dtype_str = _select_dtype()

    return {
        "model_path": _model_path,
        "pipeline_type": _pipeline_type,
        "dtype": dtype_str,
        "lora_loaded": _current_lora_name,
        "default_guidance_scale": defaults["guidance_scale"],
        "default_steps": defaults["steps"],
    }


def _resolve_model_path(model_name: str) -> str:
    """Resolve a model name to its filesystem path by searching watched directories."""
    if not model_name:
        return ""
    # If it's already a valid directory path, use it directly
    if Path(model_name).is_dir():
        return model_name

    # Search common model directories
    search_dirs = [
        Path.home() / "models" / "image",
        Path.home() / "models" / "multimodal",
        Path.home() / "models",
    ]
    for search_dir in search_dirs:
        if not search_dir.is_dir():
            continue
        candidate = search_dir / model_name
        if candidate.is_dir() and (candidate / "model_index.json").exists():
            logger.info("Resolved model '%s' to %s", model_name, candidate)
            return str(candidate)

    logger.warning("Could not resolve model '%s' to a filesystem path", model_name)
    return model_name


def main():
    parser = argparse.ArgumentParser(description="Diffusers image generation runner")
    parser.add_argument("--model", type=str, default="", help="Model name or path")
    parser.add_argument("--port", type=int, default=8005, help="Port to serve on")
    parser.add_argument("--host", default="0.0.0.0", help="Host to bind to")
    args = parser.parse_args()

    # Resolve model name to filesystem path
    model_path = _resolve_model_path(args.model)

    # Store model_path on app.state so the lifespan can pick it up
    app.state.model_path = model_path

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
