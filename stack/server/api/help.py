"""GET /help — machine-readable API documentation for AI agents."""

from fastapi import Request
from fastapi.responses import Response

_HELP_MD = r"""# Stack API Reference

Stack is an AI Model Control Plane for NVIDIA DGX Spark (128 GB unified memory, ARM64).
It manages LLM, image, voice, and music backends through a unified REST + WebSocket API.

- **Base URL:** `https://spark01.badger-eel.ts.net`
- **All endpoints** are under `/api/v1` unless noted otherwise.
- **Auth:** External API endpoints (`/api/v1/*/external/*`) require `Authorization: Bearer <api_key>`.
- **Responses:** Unhandled errors return `{"error": "...", "detail": "...", "request_id": "..."}`.

---

## Table of Contents

1. [Quick Start](#quick-start)
2. [System & Health](#system--health)
3. [Model Lifecycle](#model-lifecycle)
4. [Memory Planning](#memory-planning)
5. [LLM — OpenAI-Compatible Chat](#llm--openai-compatible-chat)
6. [Image Generation](#image-generation)
7. [Image — External API](#image--external-api)
8. [Voice — Speech-to-Text (Whisper)](#voice--speech-to-text-whisper)
9. [Voice — Text-to-Speech (F5-TTS)](#voice--text-to-speech-f5-tts)
10. [Voice — Presets](#voice--presets)
11. [Voice — History](#voice--history)
12. [Voice — Batch Generation](#voice--batch-generation)
13. [Voice — Dialogue](#voice--dialogue)
14. [Voice — Conversation Pipeline](#voice--conversation-pipeline)
15. [Voice — Streaming & WebSocket](#voice--streaming--websocket)
16. [Voice — External API](#voice--external-api)
17. [Voice — Pronunciations & Ambient](#voice--pronunciations--ambient)
18. [Music — Generation](#music--generation)
19. [Music — Advanced Features](#music--advanced-features)
20. [Music — Chat Assistant](#music--chat-assistant)
21. [Music — Presets, History & Samples](#music--presets-history--samples)
22. [Music — LoRA Style Models](#music--lora-style-models)
23. [Music — External API](#music--external-api)
24. [Conversations](#conversations)
25. [Templates](#templates)
26. [Services](#services)
27. [Configuration](#configuration)
28. [Activity Log & Docs](#activity-log--docs)
29. [WebSocket — System Status](#websocket--system-status)

---

## Quick Start

```bash
BASE="https://spark01.badger-eel.ts.net"

# Check what's running
curl $BASE/api/v1/system/status

# Start a model
curl -X POST $BASE/api/v1/models/ace-step/start

# Generate music
curl -X POST $BASE/api/v1/music/generate \
  -H "Content-Type: application/json" \
  -d '{"config": {"caption": "Chill lo-fi beat", "duration": 30, "instrumental": true}}'

# Generate an image
curl -X POST $BASE/api/v1/image/generate \
  -H "Content-Type: application/json" \
  -d '{"config": {"prompt": "A mountain sunset in watercolor style", "width": 1024, "height": 1024}}'

# Chat with the LLM
curl -X POST $BASE/api/v1/llm/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"qwen-122b","messages":[{"role":"user","content":"Hello!"}]}'
```

---

## System & Health

| Method | Path | Description |
|--------|------|-------------|
| GET | `/healthz` | Lightweight liveness check. Returns 503 during shutdown |
| GET | `/api/v1/system/status` | Full system status: memory breakdown, running models, capabilities |
| GET | `/api/v1/system/health` | Per-service health rollup with probe results (cached 10 s) |

**System Status Response:**
```json
{
  "memory": {
    "total_gb": 128.0,
    "available_gb": 95.0,
    "used_gb": 33.0
  },
  "running_models": [
    {
      "id": "whisper-stt",
      "type": "stt",
      "memory_used_gb": 3.0,
      "endpoint": "http://localhost:8010",
      "uptime_seconds": 3600,
      "requests_served": 42
    }
  ],
  "capabilities": {
    "chat_completion": true,
    "speech_to_text": true,
    "text_to_speech": true
  }
}
```

---

## Model Lifecycle

All AI models (LLM, image, voice, music) follow the same lifecycle: **discover → start → use → stop**.
The Arbiter tracks unified memory (reads `/proc/meminfo`) to prevent OOM when launching models.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/models` | List all registered models with status |
| GET | `/api/v1/models/{id}` | Get model details (status, endpoint, VRAM estimate) |
| POST | `/api/v1/models/{id}/start` | Start model — allocates memory, launches process |
| POST | `/api/v1/models/{id}/stop` | Stop model — releases memory |
| POST | `/api/v1/models/{id}/restart` | Restart model |
| POST | `/api/v1/registry/scan` | Trigger model discovery scan |

**Registered services (from config):**

| ID | Type | VRAM | Port | Description |
|----|------|------|------|-------------|
| `whisper-stt` | stt | 3 GB | 8010 | Whisper large-v3, int8, CPU-based |
| `f5-tts` | tts | 6 GB | 8011 | F5-TTS with zero-shot voice cloning |
| `ace-step` | music | 13 GB | 8012 | ACE-Step 1.5 music generation |
| `qwen-122b` | llm | 75 GB | 8013 | Qwen 3.5 122B INT4 (vLLM) |
| `ernie-image` | image_gen | 26 GB | 8014 | ERNIE-Image-Turbo (Diffusers) |

**Example — start and poll:**
```bash
curl -X POST $BASE/api/v1/models/ace-step/start
# {"status": "started", "model": {"id": "ace-step", "status": "loading", ...}}

# Poll until status becomes "running"
curl $BASE/api/v1/models/ace-step
```

**Important:** 128 GB total − 8 GB system − 2 GB Stack overhead = ~118 GB usable. Only 1–2 large models fit at once. Use `/api/v1/evaluate` to check before starting.

---

## Memory Planning

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/evaluate` | Dry-run: check if a model fits in available memory |
| POST | `/api/v1/plan` | Create a multi-action plan (start/stop multiple models) |
| POST | `/api/v1/execute` | Execute a previously created plan |

**Evaluate before starting:**
```bash
curl -X POST $BASE/api/v1/evaluate \
  -H "Content-Type: application/json" \
  -d '{"model_id": "ace-step"}'
# {"feasible": true, "required_memory_gb": 13.0, "available_memory_gb": 95.0}
```

**Plan a model swap:**
```bash
# Plan: stop music, start LLM
curl -X POST $BASE/api/v1/plan \
  -H "Content-Type: application/json" \
  -d '{"actions": [{"action": "stop", "model_id": "ace-step"}, {"action": "start", "model_id": "qwen-122b"}]}'
# {"plan_id": "abc123", "feasible": true, ...}

curl -X POST $BASE/api/v1/execute \
  -H "Content-Type: application/json" \
  -d '{"plan_id": "abc123"}'
```

---

## LLM — OpenAI-Compatible Chat

Served via vLLM with a Stack-managed proxy. Compatible with the `openai` Python SDK.

**Start the model:** `POST /api/v1/models/qwen-122b/start`

### Proxy Routes

All LLM requests go through `/api/v1/llm/*`. The proxy forwards to vLLM.

| Method | Path | Description |
|--------|------|-------------|
| * | `/api/v1/llm/{path}` | Proxy to vLLM. Supports SSE streaming when `"stream": true` |
| POST | `/api/v1/llm/v1/chat/completions` | Chat completion (OpenAI-compatible) |
| POST | `/api/v1/llm/v1/completions` | Text completion |
| GET | `/api/v1/llm/v1/models` | List available LLM models |

**Example (curl):**
```bash
curl -X POST $BASE/api/v1/llm/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "qwen-122b",
    "messages": [{"role": "user", "content": "Explain quantum computing"}],
    "max_tokens": 200,
    "stream": true
  }'
```

**Example (Python SDK):**
```python
from openai import OpenAI

client = OpenAI(base_url="https://spark01.badger-eel.ts.net/api/v1/llm/v1", api_key="not-needed")
response = client.chat.completions.create(
    model="qwen-122b",
    messages=[{"role": "user", "content": "Hello!"}],
    max_tokens=200,
)
print(response.choices[0].message.content)
```

### vLLM Statistics

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/models/qwen-122b/vllm-stats` | vLLM Prometheus metrics (prompt/sec, GPU cache, etc.) |
| GET | `/api/v1/models/qwen-122b/request-log` | Recent request log |

---

## Image Generation

Powered by FLUX.2 Klein 9B (~40 GB memory) via the Diffusers backend. Auto-starts when you generate.

### Generation

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/image/generate` | Start image generation |
| GET | `/api/v1/image/generate/{gen_id}` | Poll generation status |
| GET | `/api/v1/image/generate/{gen_id}/image/{index}` | Get image (0-based index). `?format=png\|jpeg\|webp` for conversion |
| GET | `/api/v1/image/generate/{gen_id}/thumbnail/{index}` | Get 256×256 thumbnail (PNG) |
| POST | `/api/v1/image/generate/batch` | Batch generation (max 10 configs) |
| POST | `/api/v1/image/generate/scheduled` | Schedule for future time (`?scheduled_for=ISO8601`) |

**Generate request body** (`application/json`):

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| config.prompt | string | *required* | Text prompt describing the desired image |
| config.negative_prompt | string | "" | What to avoid |
| config.width | int | 1024 | Width in pixels (256–2048) |
| config.height | int | 1024 | Height in pixels (256–2048) |
| config.num_inference_steps | int | 28 | Diffusion steps (1–100) |
| config.guidance_scale | float | 3.5 | Classifier-free guidance (0.0–50.0) |
| config.seed | int | null | Random seed for deterministic output (enables caching) |
| config.num_images | int | 1 | Number of images per generation (1–4) |
| config.lora_name | string | "" | LoRA adapter name |
| config.lora_strength | float | 1.0 | LoRA strength (0.0–1.0) |
| config.output_format | string | "png" | Output format: `png`, `jpeg`, `webp` |
| config.scheduler | string | "" | Optional scheduler override |

**Example:**
```bash
# Generate a single image
curl -X POST $BASE/api/v1/image/generate \
  -H "Content-Type: application/json" \
  -d '{
    "config": {
      "prompt": "A serene mountain lake at golden hour, watercolor style",
      "width": 1024,
      "height": 768,
      "num_inference_steps": 28,
      "guidance_scale": 3.5,
      "seed": 42
    }
  }'
# {"id": "gen_abc123", "status": "started", ...}

# Poll until completed
curl $BASE/api/v1/image/generate/gen_abc123
# {"id": "gen_abc123", "status": "completed", "image_paths": [...]}

# Download the image
curl $BASE/api/v1/image/generate/gen_abc123/image/0 -o output.png

# Get as JPEG
curl "$BASE/api/v1/image/generate/gen_abc123/image/0?format=jpeg" -o output.jpg

# Batch generate
curl -X POST $BASE/api/v1/image/generate/batch \
  -H "Content-Type: application/json" \
  -d '[
    {"config": {"prompt": "A cat in space", "width": 512, "height": 512}},
    {"config": {"prompt": "A dog surfing", "width": 512, "height": 512}}
  ]'
# {"batch_id": "xyz", "generations": [{"id": "...", "status": "started"}, ...]}

# Scheduled generation
curl -X POST "$BASE/api/v1/image/generate/scheduled?scheduled_for=2026-06-12T08:00:00Z" \
  -H "Content-Type: application/json" \
  -d '{"config": {"prompt": "Morning light on a forest", "seed": 42}}'
```

### Presets

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/image/presets` | List saved presets |
| POST | `/api/v1/image/presets` | Create preset (JSON: `name`, `config`) |
| PATCH | `/api/v1/image/presets/{id}` | Update preset |
| DELETE | `/api/v1/image/presets/{id}` | Delete preset |

### LoRA Adapters

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/image/loras` | List available LoRA style adapters |

Each LoRA has: `name`, `display_name`, `trigger_words`, `strength`, `size_mb`, `description`.
Use `lora_name` in the generate config to apply a style.

### History

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/image/history` | List history. Filters: `?starred=true&search=cat&width=1024&date_from=2026-06-01` |
| PATCH | `/api/v1/image/history/{id}` | Star/tag a generation |
| DELETE | `/api/v1/image/history/{id}` | Delete generation and files |

---

## Image — External API

JSON-based endpoints for programmatic access. **Requires Bearer token auth.**
All paths are prefixed with `/api/v1/image/external`.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/image/external/health` | Service health and model state |
| GET | `/api/v1/image/external/loras` | List LoRA adapters |
| POST | `/api/v1/image/external/generate` | Generate image (JSON body, same `config` schema) |
| GET | `/api/v1/image/external/generate/{id}` | Poll status |
| GET | `/api/v1/image/external/generate/{id}/image/{index}` | Get image. `?format=png\|jpeg\|webp` |
| POST | `/api/v1/image/external/generate/batch` | Batch (JSON: `{"generations": [ImageConfig, ...]}`, max 10) |
| GET | `/api/v1/image/external/history` | History with search/filter params |

```bash
curl -X POST $BASE/api/v1/image/external/generate \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"config": {"prompt": "A cyberpunk city at night", "width": 1024, "height": 1024}}'
# {"id": "abc123", "status": "started"}

curl $BASE/api/v1/image/external/generate/abc123/image/0 \
  -H "Authorization: Bearer YOUR_API_KEY" -o image.png
```

---

## Voice — Speech-to-Text (Whisper)

Whisper large-v3 with int8 quantization. ~3 GB memory. CPU-based.

**Start:** `POST /api/v1/models/whisper-stt/start`

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/voice/transcribe` | Transcribe audio to text |

**Request:** `multipart/form-data`

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| file | file | yes | Audio file (wav, mp3, webm, flac, ogg) |
| language | string | no | Language hint, e.g. `"en"`, `"es"`, `"fr"` |

**Response:** `{"text": "Hello world", "language": "en", "duration": 3.2}`

```bash
curl -X POST $BASE/api/v1/voice/transcribe \
  -F "file=@recording.mp3" -F "language=en"
```

---

## Voice — Text-to-Speech (F5-TTS)

F5-TTS with zero-shot voice cloning. ~6 GB memory.

**Start:** `POST /api/v1/models/f5-tts/start`

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/voice/synthesize` | Synthesize speech (`multipart/form-data`) |
| POST | `/api/v1/voice/synthesize/stream` | Stream audio chunks for real-time playback |
| POST | `/api/v1/voice/synthesize/markup` | Synthesize with SSML-like control tags (JSON body) |

**`/voice/synthesize` Request:** `multipart/form-data`

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| text | string | *required* | Text to synthesize |
| preset_id | string | "" | Voice preset ID |
| ref_audio | file | — | Custom reference audio for voice cloning |
| ref_text | string | "" | Text matching the reference voice sample |
| speed | float | 1.0 | Speech speed (0.5–2.0) |
| cfg_strength | float | 1.0 | Voice matching strength (0.5–5.0). Higher = closer match |
| nfe_step | int | 32 | Quality steps (8–64). Higher = better but slower |
| sway_sampling_coef | float | -1.0 | Variation: -1.0 consistent, 1.0 random |
| remove_silence | bool | false | Strip silence from output |
| seed | string | "" | Random seed for reproducibility |
| cross_fade_duration | float | 0.15 | Cross-fade between chunks (seconds) |
| output_format | string | "wav" | Output format: `wav`, `mp3`, `ogg` |

**Response:** Audio binary. Header `X-Generation-Id` contains the history ID.

```bash
# Basic synthesis
curl -X POST $BASE/api/v1/voice/synthesize \
  -F "text=Hello, this is a test." -o output.wav

# Synthesize as MP3
curl -X POST $BASE/api/v1/voice/synthesize \
  -F "text=Hello." -F "output_format=mp3" -o output.mp3

# Voice cloning from a reference clip
curl -X POST $BASE/api/v1/voice/synthesize \
  -F "text=This sounds like the reference speaker." \
  -F "ref_audio=@voice_sample.wav" \
  -F "ref_text=This is what the reference speaker sounds like." \
  -F "cfg_strength=2.5" -o cloned.wav

# Using a preset
curl -X POST $BASE/api/v1/voice/synthesize \
  -F "text=Speaking with a saved voice." -F "preset_id=abc123" -o preset.wav
```

**Markup synthesis** — control tags: `[slow]...[/slow]`, `[fast]...[/fast]`, `[whisper]...[/whisper]`, `[break]`, `[pause:2s]`:
```bash
curl -X POST $BASE/api/v1/voice/synthesize/markup \
  -H "Content-Type: application/json" \
  -d '{"text": "Normal. [slow]Slower.[/slow] [pause:1s] [whisper]Secret.[/whisper]", "preset_id": "abc123"}' \
  -o markup.wav
```

---

## Voice — Presets

Presets store a reference audio clip + text so you can reuse a voice without re-uploading.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/voice/presets` | List presets. Filters: `?q=search&emotion=warm&tag=spanish` |
| GET | `/api/v1/voice/presets/{id}/audio` | Get preset reference audio (WAV) |
| POST | `/api/v1/voice/presets` | Create preset (`multipart`: name, audio, ref_text, gender, accent) |
| PATCH | `/api/v1/voice/presets/{id}` | Update fields or audio |
| DELETE | `/api/v1/voice/presets/{id}` | Delete preset and audio |

---

## Voice — History

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/voice/history` | List history. Filter: `?starred=true` |
| GET | `/api/v1/voice/history/{id}/audio` | Get generated audio (WAV) |
| PATCH | `/api/v1/voice/history/{id}` | Update (star, tags) |
| DELETE | `/api/v1/voice/history/{id}` | Delete generation |
| POST | `/api/v1/voice/history/{id}/regenerate` | Re-generate from saved params |

---

## Voice — Batch Generation

Process many texts in one job. Poll for status, then download as ZIP.

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/voice/batch` | Start batch job |
| GET | `/api/v1/voice/batch/{job_id}` | Poll status |
| GET | `/api/v1/voice/batch/{job_id}/download` | Download completed batch (ZIP) |

```bash
curl -X POST $BASE/api/v1/voice/batch \
  -H "Content-Type: application/json" \
  -d '{"texts": ["First line.", "Second line."], "preset_id": "abc123"}'
# {"job_id": "xyz789", "total": 2}

curl $BASE/api/v1/voice/batch/xyz789/download -o batch.zip
```

---

## Voice — Dialogue

Generate multi-speaker dialogue with different presets per speaker.

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/voice/dialogue/preview` | Parse script, return speakers/lines (no audio) |
| POST | `/api/v1/voice/dialogue` | Synthesize full dialogue to WAV |

```bash
curl -X POST $BASE/api/v1/voice/dialogue \
  -H "Content-Type: application/json" \
  -d '{
    "script": "Alice: Welcome to the show.\nBob: Thanks for having me!",
    "speaker_presets": {"Alice": "preset-alice", "Bob": "preset-bob"},
    "nfe_step": 32
  }' -o dialogue.wav
```

---

## Voice — Conversation Pipeline

Full voice-to-voice: STT → LLM → TTS. Send audio, get back transcription, LLM response, and synthesized reply.

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/voice/conversation` | Audio in → audio + text out |

**Request:** `multipart/form-data`

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| audio | file | yes | User speech audio |
| voice | file | no | Reference voice for TTS response |
| system_prompt | string | no | System prompt for LLM (default: helpful assistant) |
| history | string | no | JSON string of conversation history messages |
| language | string | no | Language hint (default: `"en"`) |

**Response:** `{"transcription": "...", "response": "...", "audio": "<base64 WAV>"}`

```bash
curl -X POST $BASE/api/v1/voice/conversation \
  -F "audio=@my_question.wav" -F "language=en" -F "voice=@reference.wav"
```

---

## Voice — Streaming & WebSocket

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/voice/synthesize/stream` | Stream audio chunks (same params as `/synthesize`) |
| WS | `/ws/tts` | WebSocket TTS — send JSON config, receive binary audio chunks |

**WebSocket TTS protocol:**
1. Connect to `wss://spark01.badger-eel.ts.net/ws/tts`
2. Send JSON: `{"text": "Hello", "preset_id": "...", "speed": 1.0, ...}`
3. Receive: binary WAV chunks
4. Final message: `{"type": "done", "duration": 2.5, "bytes": 220500}`

---

## Voice — External API

JSON-based endpoints for programmatic access. **Requires Bearer token auth.**
All paths are prefixed with `/api/v1/voice/external`.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/voice/external/health` | Check STT/TTS availability |
| GET | `/api/v1/voice/external/presets` | List presets |
| POST | `/api/v1/voice/external/synthesize` | JSON-based TTS (no multipart). Returns full audio |
| POST | `/api/v1/voice/external/synthesize/stream` | Streaming TTS — chunked WAV |
| POST | `/api/v1/voice/external/transcribe` | Transcribe raw audio bytes (body = audio binary) |

```bash
# Check health
curl $BASE/api/v1/voice/external/health
# {"stt": "running", "tts": "running"}

# Synthesize (JSON body, full audio)
curl -X POST $BASE/api/v1/voice/external/synthesize \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"text": "Hello from the external API.", "preset_id": "abc123"}' \
  -o output.wav

# Transcribe (raw audio body)
curl -X POST $BASE/api/v1/voice/external/transcribe \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: audio/wav" \
  --data-binary @recording.wav
```

---

## Voice — Pronunciations & Ambient

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/voice/pronunciations` | List pronunciation dictionary entries |
| POST | `/api/v1/voice/pronunciations` | Add pronunciation entry (JSON or form) |
| PATCH | `/api/v1/voice/pronunciations/{id}` | Update entry |
| DELETE | `/api/v1/voice/pronunciations/{id}` | Delete entry |
| GET | `/api/v1/voice/ambient` | List ambient background tracks |
| POST | `/api/v1/voice/ambient` | Upload ambient track |
| DELETE | `/api/v1/voice/ambient/{id}` | Delete ambient track |
| POST | `/api/v1/voice/compare/{preset_id}` | A/B comparison synthesis |
| POST | `/api/v1/voice/mix` | Mix voice with ambient (ducking support) |

Pronunciation entries are auto-applied during synthesis.

---

## Music — Generation

Powered by ACE-Step 1.5 (~13 GB memory). Auto-starts when you generate.

**Start manually:** `POST /api/v1/models/ace-step/start`

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/music/generate` | Start music generation |
| GET | `/api/v1/music/generate/{gen_id}` | Poll generation status |
| GET | `/api/v1/music/generate/{gen_id}/audio` | Download audio. `?output_format=mp3\|wav\|ogg\|flac` (default mp3) |
| GET | `/api/v1/music/generate/{gen_id}/waveform` | Waveform visualization (PNG, 640×120) |

**Generate request body** (`application/json`):

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| config.title | string | "" | Song title |
| config.caption | string | "" | Rich description of desired sound (**most important creative input**) |
| config.lyrics | string | "" | Full lyrics with section tags: `[Verse]`, `[Chorus]`, `[Bridge]` |
| config.genre | string | "" | Genre: Pop, Rock, Jazz, Electronic, etc. |
| config.sub_style | string | "" | Sub-style or artist reference |
| config.tempo | string | "120" | BPM as string (60–200) |
| config.mood | string | "" | Mood: Upbeat, Melancholic, Energetic, etc. |
| config.instrumentation | string | "" | Instruments to feature |
| config.vocal_description | string | "" | Singer description (gender, tone, style) |
| config.duration | int | 180 | Duration in seconds (10–600) |
| config.language | string | "English" | Vocal language |
| config.key | string | "" | Musical key (e.g. `"C major"`, `"A minor"`) |
| config.time_signature | string | "4/4" | Time signature |
| config.instrumental | bool | false | No vocals |
| config.negative_prompt | string | "" | What to avoid |
| config.inference_steps | int | — | Diffusion steps |
| config.guidance_scale | float | — | Classifier-free guidance |
| config.lora_name | string | "" | LoRA style model name |
| config.lora_strength | float | 1.0 | LoRA strength (0.0–1.0) |
| config.seed | int | null | Random seed for deterministic output (enables caching) |
| config.fade_in | float | 0.0 | Fade-in seconds (0.0–10.0) |
| config.fade_out | float | 0.0 | Fade-out seconds (0.0–10.0) |

```bash
curl -X POST $BASE/api/v1/music/generate \
  -H "Content-Type: application/json" \
  -d '{
    "config": {
      "title": "Summer Vibes",
      "caption": "Upbeat electronic dance track with heavy bass and euphoric synths",
      "lyrics": "[Intro]\n[Verse 1]\nDancing in the sunlight\n[Chorus]\nSummer vibes forever\n[Outro]",
      "genre": "Electronic",
      "tempo": "128",
      "mood": "Upbeat",
      "duration": 180
    }
  }'
# {"status": "started", "id": "gen_abc123"}

# Poll until completed
curl $BASE/api/v1/music/generate/gen_abc123

# Download as MP3 (default)
curl $BASE/api/v1/music/generate/gen_abc123/audio -o song.mp3

# Download as WAV (lossless)
curl "$BASE/api/v1/music/generate/gen_abc123/audio?output_format=wav" -o song.wav

# Waveform preview
curl $BASE/api/v1/music/generate/gen_abc123/waveform -o waveform.png
```

---

## Music — Advanced Features

### Batch Generation (max 10)

```bash
curl -X POST $BASE/api/v1/music/generate/batch \
  -H "Content-Type: application/json" \
  -d '[
    {"config": {"title": "Track 1", "caption": "Ambient pad", "duration": 30, "instrumental": true, "seed": 100}},
    {"config": {"title": "Track 2", "caption": "Jazz trio", "duration": 30, "instrumental": true, "seed": 101}}
  ]'
# {"batch_id": "abc123", "generations": [{"id": "...", "status": "started"}, ...]}
```

### Scheduled Generation

```bash
curl -X POST "$BASE/api/v1/music/generate/scheduled?scheduled_for=2026-06-10T08:00:00Z" \
  -H "Content-Type: application/json" \
  -d '{"config": {"title": "Morning Track", "caption": "Gentle acoustic", "duration": 60, "instrumental": true}}'
# {"id": "...", "status": "scheduled", "scheduled_for": "...", "delay_seconds": 3600}
```

### Response Caching

Generations with `seed` set are automatically cached. Repeating the same config returns instantly (~18 ms vs ~7 s).

### Post-Processing

All generations receive automatic volume normalization (EBU R128, -14 LUFS) and optional fade in/out.

---

## Music — Chat Assistant

LLM-powered music production assistant. Searches the web for lyrics/artist info, outputs structured music config.

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/music/chat` | Stream LLM chat with web search tools |

**Request body** (`application/json`):

| Field | Type | Description |
|-------|------|-------------|
| messages | array | Chat messages in OpenAI format |
| language | string | Response language (default: `"English"`) |
| selected_config | object | Optional current config being edited |

**Response:** SSE stream. Final output includes a `<<CONFIG>>...<<END>>` JSON block with music generation parameters.

```bash
curl -X POST $BASE/api/v1/music/chat \
  -H "Content-Type: application/json" \
  -d '{"messages": [{"role": "user", "content": "I want a chill lo-fi hip hop beat with vinyl crackle"}]}'
```

---

## Music — Presets, History & Samples

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/music/presets` | List presets |
| POST | `/api/v1/music/presets` | Create preset |
| PATCH | `/api/v1/music/presets/{id}` | Update preset |
| DELETE | `/api/v1/music/presets/{id}` | Delete preset |
| GET | `/api/v1/music/history` | History. Filters: `?starred=true&genre=Electronic&search=bass&date_from=2026-06-01` |
| PATCH | `/api/v1/music/history/{id}` | Star/tag a generation |
| DELETE | `/api/v1/music/history/{id}` | Delete generation |
| GET | `/api/v1/music/samples` | List audio samples |
| POST | `/api/v1/music/samples` | Upload sample (`multipart`: name, audio) |
| GET | `/api/v1/music/samples/{id}/audio` | Get sample audio |
| DELETE | `/api/v1/music/samples/{id}` | Delete sample |

---

## Music — LoRA Style Models

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/music/loras` | List available LoRA style adapters |

Each LoRA has: `name`, `display_name`, `trigger_words`, `strength`, `size_mb`, `description`.
Use `lora_name` in the generate config to apply.

---

## Music — External API

JSON-based endpoints for programmatic access. **Requires Bearer token auth.**
All paths are prefixed with `/api/v1/music/external`.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/music/external/health` | Service health with model state, gen count, avg time |
| GET | `/api/v1/music/external/loras` | List LoRA adapters |
| POST | `/api/v1/music/external/generate` | Start generation (JSON body, same `config` schema) |
| GET | `/api/v1/music/external/generate/{id}` | Poll status |
| GET | `/api/v1/music/external/generate/{id}/audio` | Download audio. `?output_format=mp3\|wav\|ogg\|flac` |
| GET | `/api/v1/music/external/generate/{id}/waveform` | Waveform PNG |
| POST | `/api/v1/music/external/generate/batch` | Batch (JSON: `{"generations": [config, ...]}`, max 10) |
| GET | `/api/v1/music/external/history` | History with search/filter params |

```bash
# Health check
curl $BASE/api/v1/music/external/health \
  -H "Authorization: Bearer YOUR_API_KEY"
# {"status": "ok", "model_loaded": true, "generations_completed": 42, "average_generation_time_seconds": 4.2}

# Generate
curl -X POST $BASE/api/v1/music/external/generate \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"config": {"title": "My Song", "caption": "Upbeat funk", "genre": "Funk", "duration": 30, "instrumental": true, "seed": 999}}'
# {"id": "abc123", "status": "started"}

# Download audio
curl "$BASE/api/v1/music/external/generate/abc123/audio?output_format=wav" \
  -H "Authorization: Bearer YOUR_API_KEY" -o song.wav
```

---

## Conversations

Persistent chat session storage.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/conversations` | List conversations. Filter: `?category=chat` |
| POST | `/api/v1/conversations` | Create conversation |
| GET | `/api/v1/conversations/{id}` | Get conversation with messages |
| DELETE | `/api/v1/conversations/{id}` | Delete conversation |
| POST | `/api/v1/conversations/{id}/messages` | Add message |

---

## Templates

Reusable templates for voice and music configurations.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/templates` | List templates |
| POST | `/api/v1/templates` | Create template |
| GET | `/api/v1/templates/{id}` | Get template |
| PATCH | `/api/v1/templates/{id}` | Update template |
| DELETE | `/api/v1/templates/{id}` | Delete template |
| POST | `/api/v1/templates/{id}/use` | Use template (increments usage counter) |
| POST | `/api/v1/templates/{id}/pin` | Pin/unpin template |

---

## Services

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/services` | List all registered services |
| GET | `/api/v1/services/{id}/health` | Service health check with probe results |

---

## Configuration

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/system/config` | Get current configuration (secrets masked) |
| PATCH | `/api/v1/system/config` | Update configuration and persist to disk |
| POST | `/api/v1/system/config/reload` | Reload configuration from disk |

---

## Activity Log & Docs

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/system/activities` | Activity log. Params: `?limit=50&offset=0&type=generation` |
| GET | `/api/v1/docs` | OpenAPI spec as JSON |
| GET | `/api/v1/docs/html` | Interactive API docs (Swagger UI) |

---

## WebSocket — System Status

Real-time system status pushed to all connected clients.

| Protocol | Path | Description |
|----------|------|-------------|
| WS | `/ws` | System status stream: memory, running models, capabilities |

**Message format** (JSON, pushed every ~2 seconds):
```json
{
  "memory": {"total_gb": 128.0, "available_gb": 95.0, "used_gb": 33.0},
  "running_models": [...],
  "capabilities": {"chat_completion": true, "speech_to_text": true, ...},
  "models": [...]
}
```

Connect: `wss://spark01.badger-eel.ts.net/ws`
"""


async def help_endpoint(request: Request):
    """Return comprehensive API documentation as Markdown for AI agent consumption."""
    base = str(request.base_url).rstrip("/")
    md = _HELP_MD.replace("https://spark01.badger-eel.ts.net", base)
    return Response(content=md, media_type="text/markdown")
