# Image Generation API Design

**Date:** 2026-06-10
**Status:** Approved

## Overview

Build a complete image generation API for Stack, following the proven patterns established by the Music and Voice APIs. This includes a Diffusers runner server, internal API, external API with key auth, database persistence, and frontend UI.

The design is **model-agnostic** — any Diffusers-compatible model (Flux, SDXL, SD3, etc.) works without code changes. The runner auto-detects the pipeline type and adjusts defaults.

## Components

### 1. Runner: `stack/runners/diffusers_server.py`

Standalone FastAPI HTTP server (same pattern as acestep_server.py). Loads a Diffusers pipeline from a model path via `--model-path`.

**Endpoints:**
- `GET /health` — status, model loaded, generations completed, avg time, current LoRA
- `POST /generate` — txt2img generation, JSON body, saves output to temp file, returns file paths
- `POST /load-lora` — hot-swap a LoRA adapter
- `GET /info` — model name, pipeline type, supported features

**Generation parameters** (model-agnostic):
- `prompt`, `negative_prompt`, `width`, `height`, `num_inference_steps`, `guidance_scale`, `seed`, `num_images` (1-4)
- `lora_name`, `lora_strength`
- `output_format` (png, jpeg, webp)
- `scheduler` (optional override)

**Pipeline auto-detection:** Reads `model_index.json` to determine pipeline type (FluxPipeline, StableDiffusionXLPipeline, etc.). Adjusts default guidance_scale and step count per model family.

**Memory:** Uses `torch.float16` (or `bfloat16` on ARM). No torch.compile or hardware-specific optimizations.

**Generation tracking:** Module-level counters for completed generations, average time, current generation ID, loaded LoRA name. Async lock for concurrent generation protection.

### 2. Data Models: `stack/models.py`

**ImageConfig:**
- `prompt: str` (required)
- `negative_prompt: str = ""`
- `width: int = 1024`, `height: int = 1024` (64-aligned)
- `num_inference_steps: int = 28` (1-100)
- `guidance_scale: float = 3.5` (0-50)
- `seed: int | None = None` (enables caching when set)
- `num_images: int = 1` (1-4)
- `lora_name: str = ""`, `lora_strength: float = 1.0` (0-1)
- `output_format: str = "png"` (png, jpeg, webp)
- `scheduler: str = ""` (optional override)

**ImageGeneration:**
- `id: str`, `config: ImageConfig`, `image_paths: list[str]`
- `status: str` (pending/generating/completed/failed)
- `created_at: str`, `starred: bool`, `tags: list[str]`
- `generation_time_seconds: float = 0`
- `scheduled_for: str | None = None`

**ImagePreset:**
- `id: str`, `name: str`, `config: ImageConfig`
- `created_at: str`, `updated_at: str`

**Request models:**
- `ImageGenerateRequest` — wraps ImageConfig (same pattern as MusicGenerateRequest)
- `ImagePresetCreateRequest`, `ImagePresetUpdateRequest`
- `ImageHistoryUpdateRequest` — starred, tags

### 3. Database: `stack/migrations/005_image_history.sql`

**`image_history` table** — individual columns (not JSON blob) for SQL-level filtering:
- `id TEXT PRIMARY KEY`
- `prompt TEXT NOT NULL`, `negative_prompt TEXT DEFAULT ''`
- `width INTEGER DEFAULT 1024`, `height INTEGER DEFAULT 1024`
- `num_inference_steps INTEGER DEFAULT 28`, `guidance_scale REAL DEFAULT 3.5`
- `seed INTEGER`, `num_images INTEGER DEFAULT 1`
- `lora_name TEXT DEFAULT ''`, `lora_strength REAL DEFAULT 1.0`
- `output_format TEXT DEFAULT 'png'`, `scheduler TEXT DEFAULT ''`
- `image_paths TEXT DEFAULT '[]'` (JSON array)
- `status TEXT DEFAULT 'pending'`
- `created_at TEXT NOT NULL`
- `starred INTEGER DEFAULT 0`, `tags TEXT DEFAULT '[]'`
- `generation_time_seconds REAL DEFAULT 0`
- `scheduled_for TEXT`

**`image_presets` table:**
- `id TEXT PRIMARY KEY`, `name TEXT NOT NULL`
- `config TEXT NOT NULL` (JSON), `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`

**New methods in `stack/database.py`:**
- `save_image_generation()`, `get_image_generation()`, `update_image_generation_status()`
- `list_image_generations()` with search/filter (prompt, width, height, starred, date range)
- `delete_image_generation()`
- `get_scheduled_image_generations()` for startup recovery
- CRUD for `image_presets`

### 4. Internal API: `stack/server/api/image.py`

One init function (`init_image`), one router, same dependency injection as music.py.

**Endpoints:**

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/v1/image/generate` | Generate image(s), returns gen ID immediately |
| `GET` | `/api/v1/image/generate/{id}` | Status check |
| `GET` | `/api/v1/image/generate/{id}/image/{index}` | Get image file (format conversion via Pillow) |
| `GET` | `/api/v1/image/generate/{id}/thumbnail/{index}` | Resized thumbnail (256px) |
| `POST` | `/api/v1/image/generate/batch` | Batch up to 10 configs |
| `POST` | `/api/v1/image/generate/scheduled` | Scheduled with ISO timestamp |
| `GET` | `/api/v1/image/history` | List with search/filter |
| `PATCH` | `/api/v1/image/history/{id}` | Update star/tags |
| `DELETE` | `/api/v1/image/history/{id}` | Delete generation + files |
| `GET` | `/api/v1/image/loras` | List available LoRA adapters |
| `GET` | `/api/v1/image/presets` | List presets |
| `POST` | `/api/v1/image/presets` | Create preset |
| `PATCH` | `/api/v1/image/presets/{id}` | Update preset |
| `DELETE` | `/api/v1/image/presets/{id}` | Delete preset |

**Key behaviors:**
- Auto-starts diffusers service via `ensure_service_running()`
- Background generation via `asyncio.create_task()`, status polling via GET
- Response caching for seeded generations (`image_cache` module, same pattern as `music_cache`)
- Scheduled generation with DB persistence and startup recovery
- Format conversion via Pillow (PNG/JPEG/WebP)
- Thumbnail generation for gallery views
- LoRA discovery scanning `<model_path>/loras/` with meta.json support
- Shared `_run_generation()` helper used by both internal and external API (not duplicated)

### 5. External API: `stack/server/api/image_api.py`

API key auth, JSON-only, programmatic access. Same pattern as music_api.py.

**Endpoints:**

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/v1/image/external/health` | Service health + model info |
| `GET` | `/api/v1/image/external/loras` | List LoRA adapters |
| `POST` | `/api/v1/image/external/generate` | Generate, returns ID |
| `GET` | `/api/v1/image/external/generate/{id}` | Status check |
| `GET` | `/api/v1/image/external/generate/{id}/image/{index}` | Get image (format conversion) |
| `POST` | `/api/v1/image/external/generate/batch` | Batch up to 10 |
| `GET` | `/api/v1/image/external/history` | List with search/filter |

**Config.yaml service entry:**
```yaml
- id: flux-dev
  name: "Flux Dev (FP8)"
  type: image_gen
  backend: diffusers
  runner: stack.runners.diffusers_server
  model_name: flux-dev-fp8
  estimated_vram_gb: 16
  priority: 7
  capabilities: [text_to_image, image_to_image, lora]
  port: 8014
  startup_timeout_s: 180
```

### 6. Frontend

**New types in `web/src/types.ts`:**
- `ImageConfig` — mirrors Python model
- `ImageGeneration` — id, config, image_paths, status, starred, tags, generation_time_seconds
- `ImagePreset` — id, name, config, timestamps
- `ImageHistoryQueryParams` — search, width, height, starred, date_from, date_to, limit, offset

**New API methods in `web/src/api.ts`:**
- `generateImage(config)`, `getImageGeneration(id)`, `getImageFile(id, index, format)`
- `listImageHistory(params)`, `updateImageHistory(id, starred, tags)`, `deleteImageHistory(id)`
- `listImagePresets()`, `createImagePreset()`, `deleteImagePreset()`
- `listImageLoras()`

**New components:**
- `ImageConfigCard.tsx` — generation form: prompt, dimension presets (1024x1024, 1024x768, 768x1024), steps slider, guidance scale, seed, LoRA selector, format dropdown, preset loader, generated image grid
- `ImageGallery.tsx` — masonry/grid of history with search, filters (dimensions, starred), click-to-enlarge, format-aware download, star/tag actions

**Updated views:**
- `HelpImage.tsx` — rewrite to document new API endpoints

**Routing:** Add Image Studio route in App.tsx alongside Music/Voice studios.

## File Manifest

### New files
- `stack/runners/diffusers_server.py` — Diffusers runner (~300 lines)
- `stack/core/image_cache.py` — LRU cache for seeded generations (~100 lines)
- `stack/server/api/image.py` — Internal API (~800 lines)
- `stack/server/api/image_api.py` — External API (~400 lines)
- `stack/migrations/005_image_history.sql` — Schema migration
- `web/src/components/ImageConfigCard.tsx` — Generation form
- `web/src/components/ImageGallery.tsx` — History gallery

### Modified files
- `stack/models.py` — Add ImageConfig, ImageGeneration, ImagePreset, request models
- `stack/database.py` — Add image_history + image_presets methods
- Migrations auto-discovered from `stack/migrations/` by version number (no registration needed)
- `stack/main.py` — Register image + image_api routers, init calls
- `config.yaml` — Add flux-dev service entry
- `web/src/types.ts` — Add image types
- `web/src/api.ts` — Add image API methods
- `web/src/views/HelpImage.tsx` — Rewrite documentation
- `web/src/App.tsx` — Add Image Studio route

## Architecture Notes

- All generation logic is model-agnostic. Only the runner's pipeline auto-detection is model-specific.
- Shared `_run_generation()` helper prevents the dual-code-path bug we fixed in music.
- Config stored as individual DB columns for SQL-level filtering (learned from music where initial implementation used JSON).
- Format conversion uses Pillow (lighter than ffmpeg for images, no subprocess overhead).
- Cache only stores deterministic generations (seed required).
- External API follows the exact same pattern as voice_api.py and music_api.py.
