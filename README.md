# Stack — AI Model Control Plane

Orchestrates multiple AI backends (LLM, image, voice, music) on an **NVIDIA DGX Spark**
(GB10, sm_121, CUDA 13, ARM64, 128 GB unified memory) behind a single FastAPI dashboard
with real-time WebSocket updates. See [CLAUDE.md](CLAUDE.md) for architecture detail.

## Run

The server **must** start from the project root (where `config.yaml` lives) and **must**
use the repo virtualenv (runners inherit `sys.executable`):

```bash
/home/swhite/apps/stack/.venv/bin/python -m stack.main   # serves on :8080
```

### Deployment (this host)

Runs under a **systemd user unit** (`~/.config/systemd/user/stack.service`):

```ini
WorkingDirectory=/home/swhite/apps/stack-live
ExecStart=/home/swhite/apps/stack/.venv/bin/python -m stack.main
Restart=on-failure
```

```bash
systemctl --user restart stack.service        # restart (see caveat below)
systemctl --user status  stack.service
journalctl --user -u stack.service -f         # logs
```

Note the cross-tree coupling: live code runs from `stack-live` but uses the venv in the
sibling `stack` tree. Deploy by committing on a branch and fast-forwarding `stack-live`'s
`main`. Access is via Tailscale at `https://spark01.badger-eel.ts.net` (must be in
`cors_origins`).

### Restart caveat

A `stack.main` restart stops **all** services, so the always-on **122B LLM unloads and
takes ~2 min to reload**. Runner code (the `stack/runners/*` subprocesses) reloads on each
*service* (re)start — no full restart needed — but `main.py`, `config.yaml`, and `models.py`
changes require a full restart.

## Topology / ports

| Service | Port | Notes |
|---|---|---|
| Control plane (FastAPI) | 8080 | dashboard + REST + `/ws` |
| qwen-122b runner | 8013 | spawns vLLM (**8888**) + an OpenAI proxy (**8000**) |
| LLM proxy target | 8000 | `main.py` proxies `/api/v1/llm/*` → here |
| whisper-stt / f5-tts | 8010 / 8011 | STT / TTS |
| ace-step (music) | 8012 | ACE-Step REST API server (internal :8062) |
| ernie-image | 8014 | ERNIE-Image-Turbo (diffusers) |

Heavy models are arbiter-gated against unified memory: the 75 GB 122B is always-on; image
(~24 GB) and the media services are on-demand and the arbiter stops lower-priority services
to make room.

## Frontend

```bash
cd web && npm run dev      # dev server, proxies /api + /ws to :8080
cd web && npm run build    # builds into stack/web_static/ (served as static files)
```

## Tests

```bash
pytest                     # pytest-asyncio auto mode
```

## Configuration

`config.yaml` holds server settings, memory reservation, model registry paths, per-model
overrides, and service definitions. API keys: `STACK_API_KEYS` env (comma-separated, takes
precedence) or `api_keys` in `config.yaml`. Log level: `STACK_LOG_LEVEL` (default INFO).
Only the external `/api/v1/*/external/*` routes require an API key; the dashboard and its
`/ws` socket are guarded by the CORS origin allowlist.
