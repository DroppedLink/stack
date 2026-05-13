# Split routes.py into 3 Focused Modules

**Date:** 2026-05-01

## Context

`stack/server/api/routes.py` is 1476 lines containing system status, model control, resource planning, service management, and the entire voice API (STT, TTS, presets, history, pronunciations, batch, markup, dialogue, compare, ambient, streaming, WebSocket). This makes changes risky, reviews hard, and navigation slow.

## Goal

Replace routes.py with 3 focused router modules wired directly in main.py. No backward compat shims.

## File Structure

```
stack/server/api/
  models.py    → NEW — Pydantic request models (BatchRequest, etc.)
  system.py    → NEW — system status, model lifecycle, planning, registry
  services.py  → NEW — builtin service list, health proxy
  voice.py     → NEW — all /voice/* endpoints + voice helpers
```

Old `routes.py` is deleted.

## Module Assignments

### system.py (~300 lines)

| Endpoint | Method | Handler |
|----------|--------|---------|
| `/system/status` | GET | system_status |
| `/models` | GET | list_models |
| `/models/{model_id}` | GET | get_model |
| `/models/{model_id}/start` | POST | start_model |
| `/models/{model_id}/stop` | POST | stop_model |
| `/models/{model_id}/restart` | POST | restart_model |
| `/evaluate` | POST | evaluate |
| `/plan` | POST | create_plan |
| `/execute` | POST | execute_plan |
| `/registry/scan` | POST | trigger_scan |
| `/docs` | GET | api_docs |
| `/docs/html` | GET | api_docs_html |

Shared state: `_arbiter`, `_supervisor`, `_registry`, `_db`, `_config`
Init function: `init_system(arbiter, supervisor, registry, db, config)`

### services.py (~60 lines)

| Endpoint | Method | Handler |
|----------|--------|---------|
| `/services` | GET | list_services |
| `/services/{service_id}/health` | GET | service_health |

Private: `_get_builtin_service()`, `_get_service_endpoint()`, `_register_services()`
Shared state: `_supervisor`, `_config`
Init function: `init_services(supervisor, config)`

### voice.py (~1000 lines)

All `/voice/*` endpoints:

- `/voice/transcribe`, `/voice/synthesize` — core STT/TTS
- `/voice/presets/*` — CRUD for voice presets
- `/voice/history/*` — generation history
- `/voice/pronunciations/*` — pronunciation dictionary
- `/voice/batch/*` — batch generation
- `/voice/synthesize/markup` — markup-based synthesis
- `/voice/dialogue/*` — dialogue synthesis
- `/voice/compare/{preset_id}` — A/B comparison
- `/voice/ambient/*` — ambient tracks
- `/voice/mix` — voice + ambient mixing
- `/voice/synthesize/stream` — streaming synthesis
- `/ws/tts` — WebSocket TTS stream

Private helpers move here: `_voices_dir()`, `_load_manifest()`, `_save_manifest()`, `_ambient_dir()`, `_generate_silence()`, `_save_wav()`
Shared state: `_supervisor`, `_config`, `_db`
Init function: `init_voice(supervisor, config, db)`

### models.py (~60 lines)

Pydantic request models extracted from inline definitions:

- `BatchRequest`
- `MarkupSynthesizeRequest`
- `DialogueRequest`
- `CompareRequest`

No shared state. Pure dataclass definitions.

## Wiring in main.py

```python
from stack.server.api.system import router as system_router, init_system
from stack.server.api.services import router as services_router, init_services
from stack.server.api.voice import router as voice_router, init_voice

# In lifespan/setup:
init_system(arbiter, supervisor, registry, db, config)
init_services(supervisor, config)
init_voice(supervisor, config, db)

app.include_router(system_router, prefix="/api/v1")
app.include_router(services_router, prefix="/api/v1")
app.include_router(voice_router, prefix="/api/v1")
```

## Implementation Steps

1. Create `models.py` with extracted Pydantic classes
2. Create `system.py` — copy system/plan/model endpoints + their init
3. Create `services.py` — copy service endpoints + helpers
4. Create `voice.py` — copy all voice endpoints + helpers
5. Update `main.py` — import and wire 3 routers, remove old routes import
6. Delete `routes.py`
7. Run tests, fix any import errors
8. Smoke test all endpoint groups

## Verification

- All 36 existing tests pass (`pytest tests/ -q`)
- `curl http://localhost:8080/api/v1/system/status` returns 200
- `curl http://localhost:8080/api/v1/services` returns service list
- `curl http://localhost:8080/api/v1/voice/presets` returns presets
- No import errors in Stack startup logs
