# LoRA Style Integration for ACE-Step Music Generation

## Overview

Add LoRA (Low-Rank Adaptation) style model support to Stack's music generation pipeline. LoRAs let users apply specific musical styles (80s citypop, vintage 50s-60s, dance electronic, etc.) on top of ACE-Step's base model without retraining.

## Background

ACE-Step 1.5 natively supports LoRA loading via its Gradio API:
- `/load_lora` — load a LoRA adapter from a directory
- `/unload_lora` — unload all adapters, restore base model
- `/set_use_lora` — toggle LoRA on/off

Civitai hosts a growing library of community LoRAs. Three candidates for initial installation:

| LoRA | Size | Trigger Words | Description |
|------|------|---------------|-------------|
| 80's Citypop | 62 MB | Citypop, retro-futuristic, 80s-inspired, synth-pop | Instrumental city pop from Heart Cocktail soundtrack |
| 1951-1964 Era | ~varies | vintage, classic, 50s-60s | Mid-century music style |
| One More Dance | 624 MB | dance, electronic | Dance/electronic style |

## Proposed UI Changes

### LoRA Controls Location

In the **Advanced section** of the MusicConfigCard editor, alongside existing inference steps, solver, and bitrate controls. Follows existing dropdown/slider patterns.

```
Advanced
├── Inference Steps    [  20  ]
├── Guidance Scale     [ 15.0 ]
├── Solver             [Euler ▾]
├── Bitrate            [320k  ▾]
├── Negative Prompt    [          ]
│
├── ─── Style Model ─────────────
├── Style LoRA         [None       ▾]   ← NEW: dropdown of installed LoRAs
├── Style Strength     [1.0  ═══●  ]   ← NEW: slider 0.0-2.0
└── Trigger Words      Citypop, retro...  ← NEW: read-only, auto-populated
```

### UI Components to Add

1. **LoRA Dropdown** — in advanced section. Options from `/music/loras` endpoint. Default "None (base model)".
2. **Strength Slider** — 0.0 to 2.0, default 1.0. Controls LoRA influence on generation.
3. **Trigger Words Display** — read-only text below the dropdown. Shows recommended prompt keywords for the selected LoRA.
4. **LoRA Badge on Cards** — small colored tag on config cards when a LoRA is active (e.g., "Citypop", "Vintage").

### LoRA Auto-Prompt (Optional)

When a LoRA is selected, automatically append its trigger words to the caption field. Most LoRAs expect their trigger words in the prompt for best results.

## Backend Changes

### models.py — Extend MusicConfig

```python
class MusicConfig(BaseModel):
    # ... existing fields ...
    lora_name: str = ""          # LoRA directory name, empty = base model
    lora_strength: float = 1.0   # Blend strength 0.0-2.0
```

### New: LoRA Metadata Model

```python
class LoRAModel(BaseModel):
    name: str            # Directory name / identifier
    display_name: str    # Human-readable name
    trigger_words: str   # Recommended prompt keywords
    strength: float      # Recommended strength
    size_mb: float       # File size
    description: str     # What it does
```

### acestep_server.py — LoRA Loading

Before generation, if `lora_name` is set:
1. Call ACE-Step's `/load_lora` with the LoRA directory path
2. Call `/set_use_lora(true)`
3. Run generation with `lora_strength` parameter
4. Call `/unload_lora` after completion

LoRA directory: `/home/swhite/apps/ACE-Step-1.5/loras/{name}/`

Each LoRA directory must contain:
- `adapter_config.json` (PEFT format)
- `adapter_model.safetensors` (weights)

Note: Civitai downloads are raw `.safetensors` files. They may need to be wrapped with a PEFT `adapter_config.json` to work with ACE-Step's `/load_lora` endpoint. Verify compatibility before building the full integration.

### music.py — New Endpoints

```
GET /music/loras         → List installed LoRAs with metadata
POST /music/generate     → Updated to pass lora_name, lora_strength
```

### LoRA Metadata Storage

Store a `meta.json` in each LoRA directory:

```json
{
  "display_name": "80's Citypop",
  "trigger_words": "Citypop, retro-futuristic, 80s-inspired, synth-pop",
  "recommended_strength": 1.0,
  "description": "80s city pop style from Heart Cocktail soundtrack, purely instrumental"
}
```

### Directory Structure

```
/home/swhite/apps/ACE-Step-1.5/loras/
├── 80s-citypop/
│   ├── adapter_config.json
│   ├── adapter_model.safetensors
│   └── meta.json
├── 1951-1964-era/
│   ├── adapter_config.json
│   ├── adapter_model.safetensors
│   └── meta.json
└── one-more-dance/
    ├── adapter_config.json
    ├── adapter_model.safetensors
    └── meta.json
```

## Frontend Changes

### types.ts

```typescript
interface MusicConfig {
  // ... existing fields ...
  lora_name: string;
  lora_strength: number;
}

interface LoRAModel {
  name: string;
  display_name: string;
  trigger_words: string;
  strength: number;
  size_mb: number;
  description: string;
}
```

### api.ts

```typescript
export async function fetchLoRAs(): Promise<LoRAModel[]> {
  const res = await fetch('/music/loras');
  return res.json();
}
```

### MusicConfigCard.tsx

- Add LoRA dropdown in advanced section (populated from `fetchLoRAs()`)
- Add strength slider below dropdown
- Show trigger words when LoRA selected
- Show LoRA badge on card when active

### MusicWizard.tsx

- Fetch LoRA list on mount, pass down to config panel
- Include `lora_name` and `lora_strength` in generation requests

## Implementation Order

1. **Download and validate LoRAs** — confirm they work with ACE-Step's load_lora endpoint
2. **Backend: models + endpoint** — add fields and `/music/loras` endpoint
3. **Backend: runner integration** — wire load/unload into acestep_server.py
4. **Frontend: types + API** — update types and add fetchLoRAs
5. **Frontend: UI controls** — dropdown, slider, badge in MusicConfigCard
6. **Test end-to-end** — generate with and without LoRA, verify load/unload

## Settings Optimizations (Bonus)

While touching the music pipeline, consider adjusting defaults based on official recommendations:

| Parameter | Current | Recommended | Reason |
|-----------|---------|-------------|--------|
| guidance_scale | 15.0 | 7.0-9.0 | Over-correction at 15 |
| inference_steps | 20 | 30-40 (middle ground) | Better quality without being slow |
| solver | euler | heun | Slightly better convergence |

## Out of Scope

- Multiple LoRA stacking (ACE-Step loads one at a time)
- LoRA upload/management UI (manual file drop for now)
- LoRA training UI (ACE-Step's own Gradio at :7861 already has this)
- LoRA preview audio samples
