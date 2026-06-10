"""GET /help — machine-readable API documentation for AI agents."""

from fastapi import Request
from fastapi.responses import Response

_HELP_MD = r"""# Stack API Documentation

Stack is an AI Model Control Plane for NVIDIA DGX Spark (128 GB unified memory, ARM64).
It orchestrates LLM, image, voice, and music backends through a unified REST API.

**Base URL:** `https://spark01.badger-eel.ts.net` — all endpoints are prefixed with `/api/v1` unless noted otherwise.
**Auth:** External API endpoints require `Authorization: Bearer <api_key>`.

---

## Table of Contents

1. [System & Health](#system--health)
2. [Model Lifecycle](#model-lifecycle)
3. [Memory Planning](#memory-planning)
4. [Voice — Speech-to-Text (Whisper)](#voice--speech-to-text-whisper)
5. [Voice — Text-to-Speech (F5-TTS)](#voice--text-to-speech-f5-tts)
6. [Voice — Presets](#voice--presets)
7. [Voice — Generation History](#voice--generation-history)
8. [Voice — Batch Generation](#voice--batch-generation)
9. [Voice — Dialogue Generation](#voice--dialogue-generation)
10. [Voice — Conversation Pipeline](#voice--conversation-pipeline)
11. [Voice — Streaming & WebSocket](#voice--streaming--websocket)
12. [Voice — External API (for AI Agents)](#voice--external-api-for-ai-agents)
13. [Voice — Other Endpoints](#voice--other-endpoints)
14. [Music — Generation](#music--generation)
15. [Music — Advanced Features](#music--advanced-features)
16. [Music — Chat Assistant](#music--chat-assistant)
17. [Music — Presets, History & Samples](#music--presets-history--samples)
18. [Music — LoRA Style Models](#music--lora-style-models)
19. [Music — External API (for AI Agents)](#music--external-api-for-ai-agents)
20. [LLM — OpenAI-Compatible API](#llm--openai-compatible-api)
21. [LLM — Proxy Routes](#llm--proxy-routes)
22. [Image Generation](#image-generation)
23. [Conversations](#conversations)
24. [Templates](#templates)
25. [Configuration](#configuration)
26. [Activity Log](#activity-log)

---

## System & Health

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/system/status` | System status: memory, running models, capabilities |
| GET | `/api/v1/system/health` | Service health rollup with per-service probe results (cached 10s) |
| GET | `/healthz` | Lightweight health check (returns 503 during shutdown) |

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
      "endpoint": "http://localhost:8001",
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

All AI models (LLM, image, voice, music) follow the same lifecycle pattern: discover → start → use → stop.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/models` | List all registered models |
| GET | `/api/v1/models/{id}` | Get model details (status, endpoint, VRAM estimate) |
| POST | `/api/v1/models/{id}/start` | Start model (allocates memory, launches process) |
| POST | `/api/v1/models/{id}/stop` | Stop model (releases memory) |
| POST | `/api/v1/models/{id}/restart` | Restart model |
| POST | `/api/v1/registry/scan` | Trigger model discovery scan |

**Start a model:**
```bash
curl -X POST $BASE/api/v1/models/whisper-stt/start
# Response: {"status": "started", "model": {"id": "whisper-stt", "status": "loading", ...}}
```

**Poll until running:**
```bash
# Check status
curl $BASE/api/v1/models/whisper-stt
# When ready: {"id": "whisper-stt", "status": "running", "endpoint": "http://localhost:8001"}
```

**Common model IDs:** `whisper-stt`, `f5-tts`, `ace-step`, `qwen3-32b-q4`, `flux-dev-fp8`

---

## Memory Planning

DGX Spark has 128 GB unified memory. Use these endpoints to avoid OOM errors.

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/evaluate` | Dry-run: check if a model fits in available memory |
| POST | `/api/v1/plan` | Create a multi-action plan (start/stop multiple models) |
| POST | `/api/v1/execute` | Execute a previously created plan |

**Evaluate:**
```bash
curl -X POST $BASE/api/v1/evaluate \
  -H "Content-Type: application/json" \
  -d '{"model_id": "ace-step"}'
# Response: {"feasible": true, "required_memory_gb": 13.0, "available_memory_gb": 95.0}
```

**Plan and execute a model swap:**
```bash
curl -X POST $BASE/api/v1/plan \
  -H "Content-Type: application/json" \
  -d '{"actions": [{"action": "stop", "model_id": "ace-step"}, {"action": "start", "model_id": "qwen3-32b-q4"}]}'
# Response: {"plan_id": "abc123", "feasible": true, ...}

curl -X POST $BASE/api/v1/execute \
  -H "Content-Type: application/json" \
  -d '{"plan_id": "abc123"}'
```

---

## Voice — Speech-to-Text (Whisper)

Uses Whisper large-v3 with int8 quantization. ~3 GB memory. CPU-based, fast enough for real-time.

**Start the service:** `POST /api/v1/models/whisper-stt/start`

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/voice/transcribe` | Transcribe audio to text |

**Request:** `multipart/form-data`

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| file | file | yes | Audio file (wav, mp3, webm, flac, ogg) |
| language | string | no | Language hint, e.g. "en", "es", "fr" |

**Example:**
```bash
curl -X POST $BASE/api/v1/voice/transcribe \
  -F "file=@recording.mp3" \
  -F "language=en"
# Response: {"text": "Hello world", "language": "en", "duration": 3.2}
```

---

## Voice — Text-to-Speech (F5-TTS)

Uses F5-TTS with zero-shot voice cloning. ~6 GB memory.

**Start the service:** `POST /api/v1/models/f5-tts/start`

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/voice/synthesize` | Synthesize speech with optional voice cloning |
| POST | `/api/v1/voice/synthesize/stream` | Stream audio chunks for real-time playback |
| POST | `/api/v1/voice/synthesize/markup` | Synthesize with SSML-like control tags |

**`/voice/synthesize` Request:** `multipart/form-data`

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| text | string | *required* | Text to synthesize |
| preset_id | string | "" | Voice preset ID (resolves reference audio) |
| ref_audio | file | — | Custom reference audio for voice cloning |
| ref_text | string | "" | Reference text matching the voice sample |
| speed | float | 1.0 | Speech speed (0.5–2.0) |
| cfg_strength | float | 1.0 | Voice matching strength (0.5–5.0). Higher = closer match |
| nfe_step | int | 32 | Quality steps (8–64). Higher = better but slower |
| sway_sampling_coef | float | -1.0 | Variation: -1.0 consistent, 1.0 random |
| remove_silence | bool | false | Strip silence from output |
| seed | string | "" | Random seed for reproducibility |
| cross_fade_duration | float | 0.15 | Cross-fade between chunks (seconds) |
| output_format | string | "wav" | Output audio format: `wav`, `mp3`, or `ogg` |

**Response:** Audio binary (WAV/MP3/OGG). Header `X-Generation-Id` contains the history ID.

**Examples:**
```bash
# Basic synthesis (default voice)
curl -X POST $BASE/api/v1/voice/synthesize \
  -F "text=Hello, this is a test of the voice synthesis system." \
  -o output.wav

# Synthesize as MP3 (~10x smaller than WAV)
curl -X POST $BASE/api/v1/voice/synthesize \
  -F "text=Hello, this is a test." \
  -F "output_format=mp3" \
  -o output.mp3

# Voice cloning from a reference clip
curl -X POST $BASE/api/v1/voice/synthesize \
  -F "text=This sounds like the reference speaker." \
  -F "ref_audio=@voice_sample.wav" \
  -F "ref_text=This is what the reference speaker sounds like." \
  -F "cfg_strength=2.5" \
  -o cloned.wav

# Using a saved preset
curl -X POST $BASE/api/v1/voice/synthesize \
  -F "text=Speaking with a saved voice." \
  -F "preset_id=abc123" \
  -o preset.wav
```

**Markup synthesis** supports control tags: `[slow]...[/slow]`, `[fast]...[/fast]`, `[whisper]...[/whisper]`, `[break]`, `[pause:2s]`.
```bash
curl -X POST $BASE/api/v1/voice/synthesize/markup \
  -H "Content-Type: application/json" \
  -d '{"text": "Normal. [slow]Slower.[/slow] [pause:1s] [whisper]Secret.[/whisper]", "preset_id": "abc123"}' \
  -o markup.wav
```

---

## Voice — Presets

Presets store a reference audio clip and text so you can reuse a voice without re-uploading.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/voice/presets` | List presets. Filters: `?q=search&emotion=warm&tag=spanish` |
| GET | `/api/v1/voice/presets/{id}/audio` | Get preset reference audio (WAV) |
| POST | `/api/v1/voice/presets` | Create preset (multipart: name, audio, ref_text, gender, accent) |
| PATCH | `/api/v1/voice/presets/{id}` | Update preset fields or audio |
| DELETE | `/api/v1/voice/presets/{id}` | Delete preset and its audio |

---

## Voice — Generation History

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
# Response: {"job_id": "xyz789", "total": 2}

curl $BASE/api/v1/voice/batch/xyz789/download -o batch.zip
```

---

## Voice — Dialogue Generation

Generate multi-speaker dialogue with different voice presets per speaker.

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/voice/dialogue/preview` | Parse script, return speakers/lines (no generation) |
| POST | `/api/v1/voice/dialogue` | Synthesize full dialogue to WAV |

```bash
curl -X POST $BASE/api/v1/voice/dialogue \
  -H "Content-Type: application/json" \
  -d '{
    "script": "Alice: Welcome to the show.\nBob: Thanks for having me!",
    "speaker_presets": {"Alice": "preset-alice", "Bob": "preset-bob"},
    "nfe_step": 32
  }' \
  -o dialogue.wav
```

---

## Voice — Conversation Pipeline

Full voice-to-voice pipeline: STT → LLM → TTS. Send audio, get back transcription, LLM response, and synthesized reply audio.

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/voice/conversation` | Voice-to-voice: audio in → audio + text out |

**Request:** `multipart/form-data`

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| audio | file | yes | User speech audio |
| voice | file | no | Reference voice for TTS response |
| system_prompt | string | no | System prompt for LLM (default: helpful assistant) |
| history | string | no | JSON string of conversation history messages |
| language | string | no | Language hint (default: "en") |

**Response:** JSON with `transcription`, `response` (LLM text), and `audio` (base64-encoded WAV).

```bash
curl -X POST $BASE/api/v1/voice/conversation \
  -F "audio=@my_question.wav" \
  -F "language=en" \
  -F "voice=@reference_voice.wav"
# Response: {"transcription": "What is the weather?", "response": "I don't have...", "audio": "<base64>"}
```

---

## Voice — Streaming & WebSocket

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/voice/synthesize/stream` | Stream audio chunks (same params as /synthesize) |
| WS | `/ws/tts` | WebSocket TTS — send JSON, receive binary audio chunks |

**WebSocket protocol:**
1. Connect to `ws://host:8080/ws/tts`
2. Send JSON: `{"text": "Hello", "preset_id": "...", "speed": 1.0, ...}`
3. Receive: binary WAV chunks
4. Final message: `{"type": "done", "duration": 2.5, "bytes": 220500}`

---

## Voice — External API (for AI Agents)

JSON-based endpoints designed for programmatic access. **Requires Bearer token auth.**

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/voice/external/health` | Check STT/TTS availability |
| GET | `/api/v1/voice/external/presets` | List presets |
| POST | `/api/v1/voice/external/synthesize` | JSON-based TTS (no multipart) |
| POST | `/api/v1/voice/external/synthesize/stream` | Streaming TTS — chunked WAV for real-time playback |
| POST | `/api/v1/voice/external/transcribe` | Transcribe raw audio bytes |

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

# Streaming synthesis (audio chunks arrive as generated)
curl -X POST $BASE/api/v1/voice/external/synthesize/stream \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"text": "Hello from the streaming API.", "preset_id": "abc123"}' \
  -o output.wav

# Transcribe (raw audio body)
curl -X POST $BASE/api/v1/voice/external/transcribe \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: audio/wav" \
  --data-binary @recording.wav
```

### Other Voice Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET/POST/PATCH/DELETE | `/api/v1/voice/pronunciations/*` | Pronunciation dictionary (auto-applied during synthesis). Accepts both JSON and form data |
| POST | `/api/v1/voice/compare/{preset_id}` | A/B comparison synthesis |
| GET/POST | `/api/v1/voice/ambient` | Ambient background tracks |
| DELETE | `/api/v1/voice/ambient/{id}` | Delete ambient track |
| POST | `/api/v1/voice/mix` | Mix voice with ambient (ducking support) |

---

## Music — Generation

Powered by ACE-Step 1.5 (~13 GB memory). Stack provides its own REST API for music generation that auto-starts the service and manages the lifecycle.

**Start the service:** `POST /api/v1/models/ace-step/start` (or let auto-start handle it)

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/music/generate` | Start music generation (auto-starts ACE-Step if needed) |
| GET | `/api/v1/music/generate/{gen_id}` | Get generation status |
| GET | `/api/v1/music/generate/{gen_id}/audio` | Get generated audio (MP3) |

**Generate request body** (`application/json`):

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| config.title | string | "" | Song title |
| config.caption | string | "" | Rich description of desired sound (most important creative input) |
| config.lyrics | string | "" | Full lyrics with section tags ([Verse], [Chorus], [Bridge], etc.) |
| config.genre | string | "" | Genre (Pop, Rock, Jazz, Electronic, etc.) |
| config.sub_style | string | "" | Sub-style or artist reference |
| config.tempo | string | "120" | BPM as string (60–200) |
| config.mood | string | "" | Mood (Upbeat, Melancholic, Energetic, etc.) |
| config.instrumentation | string | "" | Instruments to feature |
| config.vocal_description | string | "" | Singer description (gender, tone, style) |
| config.duration | int | 180 | Duration in seconds (10–600) |
| config.language | string | "English" | Vocal language |
| config.key | string | "" | Musical key (e.g. "C major", "A minor") |
| config.time_signature | string | "4/4" | Time signature |
| config.instrumental | bool | false | No vocals |
| config.negative_prompt | string | "" | What to avoid |
| config.inference_steps | int | — | Diffusion steps |
| config.guidance_scale | float | — | Classifier-free guidance |
| config.lora_name | string | "" | LoRA style model name |
| config.lora_strength | float | 1.0 | LoRA strength (0.0–1.0) |
| config.seed | int | null | Random seed for deterministic generation (enables caching) |
| config.fade_in | float | 0.0 | Fade-in duration in seconds (0.0–10.0) |
| config.fade_out | float | 0.0 | Fade-out duration in seconds (0.0–10.0) |

```bash
curl -X POST $BASE/api/v1/music/generate \
  -H "Content-Type: application/json" \
  -d '{
    "config": {
      "title": "Summer Vibes",
      "caption": "An upbeat electronic dance track with heavy bass drops and euphoric synths",
      "lyrics": "[Intro]\n[Verse 1]\nDancing in the sunlight\n[Chorus]\nSummer vibes forever\n[Outro]",
      "genre": "Electronic",
      "tempo": "128",
      "mood": "Upbeat",
      "duration": 180,
      "instrumental": false
    }
  }'
# Response: {"status": "started", "id": "gen_abc123"}

# Poll status
curl $BASE/api/v1/music/generate/gen_abc123
# {"id": "gen_abc123", "status": "completed", "audio_path": "..."}

# Get audio (default MP3)
curl $BASE/api/v1/music/generate/gen_abc123/audio -o song.mp3

# Get audio in different format
curl $BASE/api/v1/music/generate/gen_abc123/audio?output_format=wav -o song.wav
curl $BASE/api/v1/music/generate/gen_abc123/audio?output_format=flac -o song.flac
curl $BASE/api/v1/music/generate/gen_abc123/audio?output_format=ogg -o song.ogg

# Get waveform visualization (PNG)
curl $BASE/api/v1/music/generate/gen_abc123/waveform -o waveform.png
```

---

## Music — Advanced Features

### Audio Format Conversion

All audio download endpoints support `output_format` query parameter: `wav`, `mp3` (default), `ogg`, `flac`.

```bash
# Download as FLAC (lossless)
curl $BASE/api/v1/music/generate/{gen_id}/audio?output_format=flac -o song.flac
```

### Waveform Preview

Generate a visual waveform PNG for any completed generation. Cached on disk after first request.

```bash
curl $BASE/api/v1/music/generate/{gen_id}/waveform -o waveform.png
# Returns: PNG image (640x120)
```

### Batch Generation

Generate multiple tracks in one request (max 10).

```bash
curl -X POST $BASE/api/v1/music/generate/batch \
  -H "Content-Type: application/json" \
  -d '[
    {"config": {"title": "Track 1", "caption": "Ambient pad", "duration": 30, "instrumental": true, "seed": 100}},
    {"config": {"title": "Track 2", "caption": "Jazz trio", "duration": 30, "instrumental": true, "seed": 101}}
  ]'
# Response: {"batch_id": "abc123", "generations": [{"id": "...", "status": "started"}, ...]}
```

### Scheduled Generation

Schedule a generation for a future time (ISO 8601 timestamp).

```bash
curl -X POST "$BASE/api/v1/music/generate/scheduled?scheduled_for=2026-06-10T08:00:00Z" \
  -H "Content-Type: application/json" \
  -d '{"config": {"title": "Morning Track", "caption": "Gentle acoustic", "duration": 60, "instrumental": true}}'
# Response: {"id": "...", "status": "scheduled", "scheduled_for": "...", "delay_seconds": 3600}
```

### History Search & Filter

```bash
# Search by text (searches title, genre, lyrics)
curl "$BASE/api/v1/music/history?search=lo-fi"

# Filter by genre
curl "$BASE/api/v1/music/history?genre=Electronic"

# Filter by date range
curl "$BASE/api/v1/music/history?date_from=2026-06-01&date_to=2026-06-09"

# Combined filters
curl "$BASE/api/v1/music/history?starred=true&genre=Pop&search=love"
```

### Response Caching

Generations with `seed` set are automatically cached. Repeating the same config returns instantly.

```bash
# First request: ~7s generation time
curl -X POST $BASE/api/v1/music/generate \
  -H "Content-Type: application/json" \
  -d '{"config": {"caption": "Test", "duration": 15, "instrumental": true, "seed": 42}}'
# Response: {"status": "started", "id": "abc123"}

# Second request with same params: instant cache hit (~18ms)
# Response: {"status": "completed", "id": "abc123", "cached": true, ...}
```

### Post-Processing

All generations automatically receive:
- **Volume normalization** — EBU R128 loudness standard (-14 LUFS)
- **Fade in/out** — Set `fade_in` and `fade_out` in config (seconds)

---

## Music — Chat Assistant

An LLM-powered music production assistant that helps design songs through conversation.
It can search the web for lyrics and artist info, then output a structured music config.

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/music/chat` | Stream LLM chat with web search/scrape tools |

**Request body** (`application/json`):

| Field | Type | Description |
|-------|------|-------------|
| messages | array | Chat messages in OpenAI format |
| language | string | Response language (default: "English") |
| selected_config | object | Optional current config being edited |

**Response:** SSE stream. When ready, outputs a `<<CONFIG>>...<<END>>` JSON block containing all music generation parameters.

```bash
curl -X POST $BASE/api/v1/music/chat \
  -H "Content-Type: application/json" \
  -d '{
    "messages": [
      {"role": "user", "content": "I want a chill lo-fi hip hop beat with vinyl crackle"}
    ]
  }'
# SSE stream with conversation + final <<CONFIG>> JSON block
```

---

## Music — Presets, History & Samples

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/music/presets` | List saved music presets |
| POST | `/api/v1/music/presets` | Create preset |
| PATCH | `/api/v1/music/presets/{id}` | Update preset |
| DELETE | `/api/v1/music/presets/{id}` | Delete preset |
| GET | `/api/v1/music/history` | List generation history. Filter: `?starred=true` |
| PATCH | `/api/v1/music/history/{id}` | Star/tag a generation |
| DELETE | `/api/v1/music/history/{id}` | Delete generation |
| GET | `/api/v1/music/samples` | List audio samples |
| POST | `/api/v1/music/samples` | Upload sample (multipart: name, audio) |
| GET | `/api/v1/music/samples/{id}/audio` | Get sample audio |
| DELETE | `/api/v1/music/samples/{id}` | Delete sample |

---

## Music — LoRA Style Models

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/music/loras` | List available LoRA style adapters |

Each LoRA has: `name`, `display_name`, `trigger_words`, `strength`, `size_mb`, `description`.
Use `lora_name` in the generate config to apply a style model.

---

## Music — External API (for AI Agents)

JSON-based endpoints for programmatic music generation. **Requires Bearer token auth.**

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/music/external/health` | Service health with model state, gen count, avg time |
| GET | `/api/v1/music/external/loras` | List available LoRA style models |
| POST | `/api/v1/music/external/generate` | Start music generation (JSON body) |
| GET | `/api/v1/music/external/generate/{id}` | Poll generation status |
| GET | `/api/v1/music/external/generate/{id}/audio` | Download audio (`?output_format=wav\|mp3\|ogg\|flac`) |
| GET | `/api/v1/music/external/generate/{id}/waveform` | Waveform preview (PNG) |
| POST | `/api/v1/music/external/generate/batch` | Batch generation (max 10 configs) |
| GET | `/api/v1/music/external/history` | History with search/filter params |

**Health check:**
```bash
curl $BASE/api/v1/music/external/health \
  -H "Authorization: Bearer YOUR_API_KEY"
# {"status": "ok", "model_loaded": true, "generations_completed": 42, "average_generation_time_seconds": 4.2}
```

**Generate music:**
```bash
curl -X POST $BASE/api/v1/music/external/generate \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "config": {
      "title": "My Song",
      "caption": "Upbeat funk with bass guitar and horns",
      "genre": "Funk",
      "tempo": "110",
      "duration": 30,
      "instrumental": true,
      "seed": 999
    }
  }'
# Response: {"id": "abc123", "status": "started", "config": {...}}
```

**Poll status:**
```bash
curl $BASE/api/v1/music/external/generate/abc123 \
  -H "Authorization: Bearer YOUR_API_KEY"
# {"id": "abc123", "status": "completed", "audio_path": "..."}
```

**Download audio (with format conversion):**
```bash
# MP3 (default)
curl $BASE/api/v1/music/external/generate/abc123/audio \
  -H "Authorization: Bearer YOUR_API_KEY" -o song.mp3

# WAV (lossless)
curl "$BASE/api/v1/music/external/generate/abc123/audio?output_format=wav" \
  -H "Authorization: Bearer YOUR_API_KEY" -o song.wav
```

**Batch generation:**
```bash
curl -X POST $BASE/api/v1/music/external/generate/batch \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"generations": [
    {"title": "Track 1", "caption": "Ambient", "duration": 15, "instrumental": true},
    {"title": "Track 2", "caption": "Rock", "duration": 15, "instrumental": true}
  ]}'
# Response: {"batch_id": "xyz", "generations": [{"id": "...", "status": "started"}, ...]}
```

**History with filters:**
```bash
curl "$BASE/api/v1/music/external/history?genre=Funk&search=bass&limit=10" \
  -H "Authorization: Bearer YOUR_API_KEY"
```

---

## LLM — OpenAI-Compatible API

LLMs are served via vLLM with an OpenAI-compatible API. Works with the `openai` Python SDK.

**Start a model:** `POST /api/v1/models/{id}/start` (e.g., `qwen3-32b-q4`)

Once running, the model's vLLM endpoint is available at the port shown in the model info.

**Direct vLLM endpoints** (on model's dynamic port):

| Method | Path | Description |
|--------|------|-------------|
| POST | `http://localhost:{port}/v1/chat/completions` | Chat completion |
| POST | `http://localhost:{port}/v1/completions` | Text completion |
| GET | `http://localhost:{port}/v1/models` | List vLLM models |

**Python example:**
```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:8100/v1",
    api_key="not-needed"
)

response = client.chat.completions.create(
    model="qwen3-32b-q4",
    messages=[{"role": "user", "content": "Hello!"}],
    max_tokens=200,
)
print(response.choices[0].message.content)
```

---

## LLM — Proxy Routes

Stack also proxies LLM requests through its own API, so you don't need to know the vLLM port.
These forward to the LLM service on port 8000.

| Method | Path | Description |
|--------|------|-------------|
| * | `/api/v1/llm/{path}` | Proxy to vLLM. Forwards: `/v1/chat/completions`, `/v1/completions`, `/v1/models` |
| * | `/api/v1/llm/v1/thinking/chat/completions` | Thinking mode (extended reasoning) |
| * | `/api/v1/llm/v1/fast/chat/completions` | Fast mode (quick responses) |

```bash
# Via proxy (no need to know the vLLM port)
curl -X POST $BASE/api/v1/llm/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "qwen3-32b-q4",
    "messages": [{"role": "user", "content": "Explain quantum computing"}],
    "stream": true
  }'
```

---

## Image Generation

Image models (Flux, SDXL) use the Diffusers backend. Managed through the generic model lifecycle API.

**Start:** `POST /api/v1/models/flux-dev-fp8/start`

Once running, inference happens through the model's own HTTP endpoint. Check the model's `/docs` or `/openapi.json` for the inference schema.

```bash
# Start model
curl -X POST $BASE/api/v1/models/flux-dev-fp8/start

# Get endpoint
curl $BASE/api/v1/models/flux-dev-fp8 | jq '.endpoint'

# Generate (schema depends on model runner)
curl -X POST $MODEL_ENDPOINT/generate \
  -H "Content-Type: application/json" \
  -d '{"prompt": "A mountain sunset", "width": 1024, "height": 1024}' \
  -o output.png
```

---

## Conversations

Persistent conversation storage for chat sessions.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/conversations` | List conversations. Filter: `?category=chat` |
| POST | `/api/v1/conversations` | Create conversation |
| GET | `/api/v1/conversations/{id}` | Get conversation with messages |
| DELETE | `/api/v1/conversations/{id}` | Delete conversation |
| POST | `/api/v1/conversations/{id}/messages` | Add message to conversation |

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

## Configuration

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/system/config` | Get current configuration (secrets masked) |
| PATCH | `/api/v1/system/config` | Update configuration and persist to disk |
| POST | `/api/v1/system/config/reload` | Reload configuration from disk |

---

## Activity Log

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/system/activities` | Activity log. Params: `?limit=50&offset=0&type=generation` |

| GET | `/api/v1/services` | List registered services |
| GET | `/api/v1/services/{id}/health` | Service health check |
| GET | `/api/v1/models/{id}/vllm-stats` | vLLM statistics (running vLLM models only) |
| GET | `/api/v1/models/{id}/request-log` | vLLM request log |
| GET | `/api/v1/docs` | API docs as JSON |
| GET | `/api/v1/docs/html` | API docs as HTML page |
"""


async def help_endpoint(request: Request):
    """Return comprehensive API documentation as Markdown for AI agent consumption."""
    base = str(request.base_url).rstrip("/")
    md = _HELP_MD.replace("http://localhost:8080", base)
    return Response(content=md, media_type="text/markdown")
