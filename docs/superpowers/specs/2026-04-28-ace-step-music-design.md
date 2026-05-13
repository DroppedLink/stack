# ACE-Step Music Generation Integration

**Date:** 2026-04-28
**Scope:** Core integration — managed service + embedded Gradio UI

## Overview

Integrate ACE-Step 1.5 as a managed music generation service in Stack. Stack handles process lifecycle and memory budgeting; ACE-Step's built-in Gradio UI is embedded in an iframe for user interaction.

## Architecture

Stack treats ACE-Step like the existing Whisper and F5-TTS services:
- Declared as a `BuiltinService` in `config.yaml`
- Launched via a runner script that starts ACE-Step's Gradio server
- Memory budgeted by the arbiter (estimated 6-12GB depending on model variant)
- Frontend "Music" tab embeds ACE-Step's Gradio UI in an iframe

## Changes

### 1. Backend: New ModelType + Backend enum values

**`stack/models.py`:**
- Add `MUSIC = "music"` to `ModelType`
- Add `ACESTEP = "acestep"` to `Backend`

### 2. Backend: ACE-Step runner script

**`stack/runners/acestep_server.py`:**
- Minimal FastAPI wrapper that launches ACE-Step's Gradio server as a subprocess
- Health check endpoint (`/health`)
- Reads ACE-Step install path from env or config
- Uses ACE-Step's `uv run acestep` command to start Gradio

### 3. Backend: Config entry

**`config.yaml`:**
- New service entry for ACE-Step with type `music`, backend `acestep`
- Points to the runner module
- Estimated VRAM: 8GB (turbo model with offloading, conservative)

### 4. Backend: ACE-Step launch profile

**`stack/core/profiles.py`:**
- New `ACEStepProfile` class that builds the launch command
- Ready pattern: "Running on local URL"
- Health check via Gradio's built-in health endpoint

### 5. Frontend: Music tab

**`web/src/views/MusicStudio.tsx`:**
- Detects if ACE-Step service is running
- If running: shows Gradio UI in a full-height iframe
- If stopped: shows a start button and model info
- Service status passed via props from App.tsx (same pattern as VoiceStudio)

**`web/src/App.tsx`:**
- Add "Music" to nav items
- Import and render `MusicStudio` component
- Pass ACE-Step running state as prop

### 6. Frontend: API client

**`web/src/api.ts`:**
- No new API calls needed — start/stop uses existing model control endpoints

### 7. Frontend: Types

**`web/src/types.ts`:**
- No changes needed — existing `ModelInfo` type covers service models

## File Manifest

| File | Action |
|------|--------|
| `stack/models.py` | Edit: add `MUSIC` to ModelType, `ACESTEP` to Backend |
| `stack/runners/acestep_server.py` | New: runner script |
| `stack/core/profiles.py` | Edit: add `ACEStepProfile` |
| `stack/config.py` | Edit: register `acestep` backend type |
| `config.yaml` | Edit: add ACE-Step service entry |
| `web/src/views/MusicStudio.tsx` | New: Music tab component |
| `web/src/App.tsx` | Edit: add Music tab |

## Out of Scope

- Custom React music UI (using Gradio instead)
- Stack-managed generation history for music
- Audio file management through Stack APIs
- Memory tracking beyond standard arbiter estimation
- LoRA training integration
