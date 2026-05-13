# Stack — AI Model Control Plane for DGX Spark

**Date**: 2026-04-24
**Status**: Approved design
**Target hardware**: NVIDIA DGX Spark (GB10 Grace Blackwell, 128 GB LPDDR5X unified memory, ARM64, sm_121)

---

## Overview

Stack is a web-based control plane for managing AI model inference on an NVIDIA DGX Spark. It provides a personal dashboard for monitoring and controlling models, and a negotiation-based API that lets remote AI agents reason about system state, request model loads, and release resources.

The system manages four model categories: text LLMs, image generation, voice/audio, and multimodal models. It runs natively on the DGX Spark as a single Python service.

### Problem it solves

- **Manual memory tuning**: vLLM's default `--gpu_memory_utilization=0.9` causes OOM on the DGX Spark's unified memory architecture. Stack auto-calculates correct flags.
- **No unified monitoring**: `nvidia-smi` shows "Memory-Usage: Not Supported" on UMA. Stack reads `/proc/meminfo` directly for accurate memory reporting.
- **No resource arbitration**: Running a 70B LLM and Flux simultaneously doesn't work in 128 GB shared memory. Stack's arbiter prevents conflicts and suggests alternatives.
- **No agent-friendly interface**: Remote AI agents have no way to discover what's running or negotiate for resources. Stack's API gives them full visibility and control.

---

## Architecture

Single Python service with three internal modules:

```
stack/
├── server/           # FastAPI application
│   ├── api/          # REST endpoints (agent API + dashboard API)
│   └── ws/           # WebSocket for real-time dashboard updates
├── core/
│   ├── arbiter.py    # Memory arbiter — reads /proc/meminfo, budgets memory
│   ├── supervisor.py # Process manager — spawns/kills/monitors model processes
│   ├── registry.py   # Model discovery — scans watched directories
│   └── profiles.py   # Model type profiles (LLM, image, voice, multimodal)
├── models/           # Pydantic models for API schemas
├── web/              # React frontend (built to static, served by FastAPI)
└── config.yaml       # System configuration
```

**Startup flow**: Service starts → scans watched directories → builds catalog of available models with estimated memory footprints → reads current memory state → serves API + dashboard. No models auto-load.

**Data flow**:
```
Remote Agent --> Agent API --> Arbiter (can this fit?) --> Supervisor (start/stop)
                     |                                        |
Dashboard --> Dashboard API ----------------------------------+
                     |
              WebSocket (real-time metrics push)
```

The Arbiter is the only module that decides what can run. The Supervisor only executes what the Arbiter approves. The API layer never bypasses the Arbiter.

---

## Memory Arbiter

The arbiter is the core of the system. It reads memory state from `/proc/meminfo` (not `nvidia-smi` or `cudaMemGetInfo`, which are unreliable on UMA) every 2 seconds.

**Memory budget model**:
```
Total LPDDR5X:     128 GB
System reserved:     8 GB  (OS, desktop, baseline services)
Stack overhead:      2 GB  (Python server, React static files)
───────────────────────────
Usable pool:       118 GB  (what the arbiter allocates to models)
```

**Auto-tuning vLLM**: When starting an LLM, the arbiter calculates the correct `--gpu_memory_utilization` flag based on actual available memory. With two LLMs running, it splits the budget. No manual tuning required.

**Conflict resolution**:

| Scenario | Arbiter response |
|---|---|
| Request fits alongside running models | Approve, start it |
| Request needs more memory | Return a sacrifice list — which models could be stopped to make room, sorted by priority |
| Request impossible (model alone exceeds pool) | Reject with explanation |
| Running model crashes | Detect via process monitor, reclaim memory budget immediately |

**Priority system**: Each loaded model has a configurable priority. Lower-priority models are suggested for eviction first. The dashboard shows memory held and what could fit if released.

**What-if endpoint**: `POST /api/v1/evaluate` returns a feasibility plan without executing it. Agents can inspect the plan before committing.

---

## Model Registry & Discovery

**Watched directories** configured in `config.yaml`:
```yaml
registry:
  watched_paths:
    - /home/swhite/models/llm
    - /home/swhite/models/image
    - /home/swhite/models/voice
    - /home/swhite/models/multimodal
  scan_interval_s: 60
```

**Detection logic** (auto-discovers model type and metadata):

| File/directory found | Model type | Memory estimate source |
|---|---|---|
| `*.gguf` | LLM (llama.cpp) | GGUF header: param count, quantization, context size |
| `config.json` + `*.safetensors` | LLM or Multimodal (HF format) | `config.json`: `model_type`, `num_hidden_layers`, `hidden_size` |
| `model_index.json` + `*/` subdirs | Diffusion pipeline (Flux, SDXL) | `model_index.json` lists components, total safetensors size |
| `*.pt` or `*.bin` in voice-like dirs | Voice/audio | File size heuristic + directory name patterns |

**Model catalog** (SQLite):

| Field | Type | Description |
|---|---|---|
| id | str | Auto-generated: "qwen3-32b-q4_k" |
| name | str | Display name: "Qwen3 32B Q4_K" |
| type | enum | LLM, IMAGE_GEN, VOICE, MULTIMODAL |
| path | str | Absolute path to model files |
| backend | enum | VLLM, LLAMACPP, COMFYUI, DIFFUSERS, WHISPER, CUSTOM |
| size_disk | int | Bytes on disk |
| estimated_vram | int | Estimated memory at runtime |
| quantization | str | "Q4_K", "FP8", "FP16", etc. |
| parameters | str | "32B", "80B", etc. |
| status | enum | AVAILABLE, LOADING, RUNNING, ERROR |
| endpoint | str | URL when running (e.g. "http://localhost:8001") |
| priority | int | Eviction priority (lower = evicted first) |
| capabilities | list | ["chat", "completion", "vision", "tts", ...] |

**New model flow**: Download model to watched directory → next scan (or manual trigger) detects it → appears as "Available" in dashboard → load via dashboard or agent API.

---

## Agent API

Base URL: `http://<dgx-spark-ip>:8080/api/v1`

Designed for remote AI agents to reason about system state, negotiate for resources, and control models without human intervention.

### Endpoints

**Discovery**:
- `GET /system/status` — Full state: memory, running models, available models, capabilities
- `GET /models` — List all known models with status
- `GET /models/{id}` — Detail on a specific model

**Control**:
- `POST /models/{id}/start` — Start a model (arbiter checks feasibility)
- `POST /models/{id}/stop` — Stop a running model, reclaim memory
- `POST /models/{id}/restart` — Restart (useful after config changes)

**Negotiation**:
- `POST /evaluate` — "What would happen if I loaded X?" (dry run, no changes)
- `POST /plan` — "Load X, stop Y and Z if needed" (dry run, returns a plan ID)
- `POST /execute` — Execute a previously evaluated plan

### Negotiation example

Agent requests image generation:

```json
// POST /evaluate
{ "action": "start", "model_id": "flux-dev-fp16" }

// Response — won't fit, with alternatives:
{
  "feasible": false,
  "required_memory_gb": 24,
  "available_memory_gb": 12,
  "conflicts": [
    { "model_id": "qwen3-32b-q4", "memory_reclaim_gb": 20, "priority": 5 },
    { "model_id": "whisper-large", "memory_reclaim_gb": 3, "priority": 2 }
  ],
  "alternatives": [
    { "model_id": "flux-dev-fp8", "required_memory_gb": 12, "feasible": true, "note": "Fits without stopping anything" },
    { "model_id": "sdxl-turbo-q8", "required_memory_gb": 7, "feasible": true, "note": "Fits without stopping anything" }
  ]
}
```

### System status response

```json
{
  "memory": {
    "total_gb": 128,
    "available_gb": 95,
    "used_by_models_gb": 23,
    "system_reserved_gb": 10
  },
  "running_models": [
    {
      "id": "qwen3-32b-q4",
      "type": "llm",
      "memory_used_gb": 20,
      "endpoint": "http://localhost:8001",
      "uptime_seconds": 3600,
      "requests_served": 142
    }
  ],
  "capabilities": {
    "chat_completion": true,
    "image_generation": false,
    "speech_to_text": true,
    "text_to_speech": false,
    "vision": false
  },
  "hardware": {
    "gpu": "NVIDIA GB10",
    "compute_capability": "sm_121",
    "cuda_version": "13.0",
    "cpu_cores": 20,
    "architecture": "aarch64"
  }
}
```

The `capabilities` object is the key signal for agents — check `"image_generation": false` to know a model must be loaded before attempting image gen.

---

## Dashboard UI

React SPA served by FastAPI at `http://<dgx-spark>:8080/`. Personal, opinionated, information-dense.

All views receive live data via WebSocket — memory bars animate, status dots change, counters update in real-time. When an agent stops a model remotely, the dashboard updates instantly.

### View 1: Overview (landing page)

Single-screen system snapshot:
- **Stats bar**: Available memory, running model count, memory in use, GPU clock, temperature
- **Memory pool bar**: Visual breakdown of 128 GB — each running model shown as a colored segment, free space as empty. Click a segment to manage that model
- **Active endpoints**: List of running models with port, name, and request count
- **Quick start**: One-click buttons for frequently-used models

### View 2: Model Catalog

Filterable, searchable list of all discovered models:
- Filter tabs: All, LLM, Image, Voice, Multimodal
- Status indicators: green dot (running), grey (available)
- Click to open detail panel with start/stop, memory impact preview, and configuration

### View 3: Model Detail / Control Panel

Per-model view when selected:
- Status, uptime, endpoint URL, memory usage (budgeted vs actual)
- Performance metrics: requests served, average latency, tokens/sec, queue depth
- Configuration: GPU utilization (auto-managed flag), max context, quantization
- Actions: Restart, Adjust Budget, View Logs (last 1000 lines from ring buffer)

### View 4: Resource Planner

Visual "what-if" sandbox:
- Drag models into a "want to run" list
- Real-time feasibility check — shows if the combination fits in memory
- Displays conflicts and suggestions
- "Apply this plan" button executes the plan through the arbiter

### View 5: System Monitor

Raw metrics for debugging:
- Memory breakdown from `/proc/meminfo` (total, available, swap)
- PSI memory pressure (some/full percentages from `/proc/pressure/memory`)
- Per-process GPU usage (PID, name, GPU memory, CPU%, GPU%)
- Disk usage, CPU/GPU temperature, fan status

---

## Process Management & Model Profiles

Each model type has a profile (Python dataclass) that defines how to launch, health-check, and estimate memory for that category.

### Profile structure

```python
class ModelProfile:
    startup_command: Callable   # builds CLI command given model + memory budget
    health_check: Callable      # confirms model is responding
    memory_model: Callable      # estimates runtime memory from model metadata
    default_port: int
    ready_pattern: str          # stdout/stderr line indicating readiness
```

Profiles: `VLLMProfile`, `ImageGenProfile`, `VoiceProfile`, `MultimodalProfile`

### VLLMProfile detail

```python
class VLLMProfile:
    def startup_command(model, mem_budget):
        utilization = mem_budget / total_available
        return [
            "python", "-m", "vllm.entrypoints.openai.api_server",
            "--model", model.path,
            "--gpu-memory-utilization", str(utilization),
            "--max-model-len", str(model.context_length),
            "--dtype", "auto",
            "--port", str(model.port),
        ]
    health_check = lambda port: requests.get(f"http://localhost:{port}/health").ok
    ready_pattern = "Uvicorn running on"
```

### Lifecycle

1. Request: start model X
2. Arbiter: check memory, approve, assign budget and port
3. Supervisor: build command via profile, spawn subprocess
4. Monitor: watch stdout/stderr for ready_pattern
5. Health check: hit endpoint, confirm responding
6. Status: RUNNING, endpoint registered

### Failure handling

| Event | Response |
|---|---|
| Process exits unexpectedly | Detect within 2s, reclaim memory, mark ERROR, log stderr tail |
| Health check fails after startup | Retry 3x over 30s, then mark ERROR |
| Model OOMs | Detect from exit code + stderr scan, flag in dashboard, suggest smaller quantization |
| Port conflict | Auto-increment to next available port |
| PSI memory pressure rising | Warn in dashboard, suggest stopping lowest-priority model |

### Process tracking

Each running model tracked as `subprocess.Popen` with:
- PID, assigned port, memory budget, start time
- stdout/stderr piped to ring buffer (last 1000 lines)
- Health check polling every 10 seconds

### Graceful shutdown

`SIGTERM` first, wait 10s, `SIGKILL` if needed. Memory budget reclaimed on process exit.

---

## Configuration

`config.yaml`:

```yaml
server:
  host: "0.0.0.0"
  port: 8080

memory:
  system_reserved_gb: 8
  stack_overhead_gb: 2
  scan_interval_s: 2

registry:
  watched_paths:
    - /home/swhite/models/llm
    - /home/swhite/models/image
    - /home/swhite/models/voice
    - /home/swhite/models/multimodal
  scan_interval_s: 60

models:
  defaults:
    backend: vllm
    priority: 5
  overrides:
    qwen3-32b-q4:
      backend: vllm
      priority: 3
      max_context: 4096
    flux-dev-fp8:
      backend: diffusers
      priority: 7
```

---

## Tech Stack

- **Backend**: Python 3.11+, FastAPI, uvicorn, subprocess for process management
- **Frontend**: React (Vite), TypeScript, TailwindCSS, WebSocket client
- **Database**: SQLite (via SQLAlchemy or aiosqlite) for model catalog
- **Real-time**: FastAPI WebSocket for dashboard push
- **Deployment**: Native on DGX Spark, systemd service for auto-start

---

## Constraints & Considerations

- **ARM64 only**: All dependencies must support aarch64. No x86_64 packages.
- **sm_121 compute capability**: Unique to GB10. Some CUDA code requires source builds. The control plane should validate compatibility during model registration.
- **Unified memory**: All memory numbers come from `/proc/meminfo`, never `nvidia-smi` or `cudaMemGetInfo`.
- **Memory bandwidth**: 273 GB/s shared between CPU and GPU — concurrent CPU-heavy and GPU-heavy workloads compete for bandwidth, not just capacity. The arbiter should warn when bandwidth-heavy models are co-located.
- **MoE models preferred**: Mixture-of-Expert models (Qwen3-Coder-Next 80B, etc.) offer the best quality-per-GB on this hardware. The UI should highlight MoE models in the catalog.
- **Single user**: No authentication or multi-tenancy needed. The API is open on the local network.
