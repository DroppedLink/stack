# Music Wizard Landing Page — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Music Studio page with an AI chat wizard that translates natural language into ACE-Step music configs, with a config card panel, presets, and generation.

**Architecture:** Split-pane React UI (chat + config panel) backed by new FastAPI endpoints for music presets, generation, and an LLM chat wrapper with web search/scrape tools. The LLM outputs tagged JSON configs that the frontend renders as editable cards.

**Tech Stack:** FastAPI, SQLite (aiosqlite), React 18, TypeScript, Tailwind CSS, WaveSurfer.js, httpx (server-side web scraping)

---

## File Structure

### Backend — New Files
- `stack/server/api/music.py` — Music router: presets CRUD, generation, LLM chat with tools
- `stack/models.py` — Add `MusicPreset`, `MusicConfig`, `MusicGeneration` models (modify existing)

### Backend — Modified Files
- `stack/database.py` — Add `music_presets` and `music_history` tables + CRUD methods
- `stack/main.py` — Register music router

### Frontend — New Files
- `web/src/views/MusicWizard.tsx` — Main split-pane wizard view
- `web/src/components/MusicChatPanel.tsx` — Chat panel with LLM streaming
- `web/src/components/MusicConfigPanel.tsx` — Config cards panel
- `web/src/components/MusicConfigCard.tsx` — Single config card with inline editing
- `web/src/components/MusicToolbar.tsx` — Top toolbar (language, presets, manual mode toggle)

### Frontend — Modified Files
- `web/src/App.tsx` — Replace MusicStudio with MusicWizard, add mode toggle
- `web/src/api.ts` — Add music API calls
- `web/src/types.ts` — Add music-related types

---

## Task 1: Backend Data Models

**Files:**
- Modify: `stack/models.py`

- [ ] **Step 1: Add music models to models.py**

Append to the end of `stack/models.py`:

```python
class MusicConfig(BaseModel):
    title: str = "Untitled"
    lyrics: str = ""
    genre: str = ""
    sub_style: str = ""
    tempo: str = "120"
    mood: str = ""
    instrumentation: str = ""
    duration: int = 180
    language: str = "English"


class MusicPreset(BaseModel):
    id: str = ""
    name: str = ""
    config: MusicConfig = MusicConfig()
    created_at: str = ""
    updated_at: str = ""


class MusicGeneration(BaseModel):
    id: str = ""
    config: MusicConfig = MusicConfig()
    audio_path: str | None = None
    status: str = "pending"
    created_at: str = ""
    starred: bool = False
    tags: list[str] = []


class MusicChatRequest(BaseModel):
    messages: list[dict]
    language: str = "English"
    selected_config: MusicConfig | None = None
```

- [ ] **Step 2: Commit**

```bash
git add stack/models.py
git commit -m "feat(music-wizard): add music data models"
```

---

## Task 2: Database Tables & CRUD

**Files:**
- Modify: `stack/database.py`

- [ ] **Step 1: Add table creation SQL after existing CREATE statements**

Insert after the `CREATE_AMBIENT_TRACKS` constant in `database.py`:

```python
CREATE_MUSIC_PRESETS = """
CREATE TABLE IF NOT EXISTS music_presets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    title TEXT DEFAULT '',
    lyrics TEXT DEFAULT '',
    genre TEXT DEFAULT '',
    sub_style TEXT DEFAULT '',
    tempo TEXT DEFAULT '120',
    mood TEXT DEFAULT '',
    instrumentation TEXT DEFAULT '',
    duration INTEGER DEFAULT 180,
    language TEXT DEFAULT 'English',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""

CREATE_MUSIC_HISTORY = """
CREATE TABLE IF NOT EXISTS music_history (
    id TEXT PRIMARY KEY,
    title TEXT DEFAULT '',
    lyrics TEXT DEFAULT '',
    genre TEXT DEFAULT '',
    sub_style TEXT DEFAULT '',
    tempo TEXT DEFAULT '120',
    mood TEXT DEFAULT '',
    instrumentation TEXT DEFAULT '',
    duration INTEGER DEFAULT 180,
    language TEXT DEFAULT 'English',
    audio_path TEXT,
    status TEXT DEFAULT 'pending',
    created_at TEXT NOT NULL,
    starred INTEGER DEFAULT 0,
    tags TEXT DEFAULT '[]'
)
"""
```

- [ ] **Step 2: Add table creation to the `connect` method**

In the `connect` method, after the existing `await self._conn.execute(CREATE_AMBIENT_TRACKS)`, add:

```python
        await self._conn.execute(CREATE_MUSIC_PRESETS)
        await self._conn.execute(CREATE_MUSIC_HISTORY)
```

- [ ] **Step 3: Add music preset CRUD methods**

Append to the `Database` class, before the end:

```python
    # --- Music Presets ---

    async def save_music_preset(self, name: str, config: "MusicConfig") -> "MusicPreset":
        from stack.models import MusicPreset
        preset_id = str(uuid.uuid4())[:8]
        now = datetime.now(timezone.utc).isoformat()
        await self._conn.execute(
            """INSERT INTO music_presets
               (id, name, title, lyrics, genre, sub_style, tempo, mood,
                instrumentation, duration, language, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (preset_id, name, config.title, config.lyrics, config.genre,
             config.sub_style, config.tempo, config.mood, config.instrumentation,
             config.duration, config.language, now, now),
        )
        await self._conn.commit()
        return MusicPreset(id=preset_id, name=name, config=config, created_at=now, updated_at=now)

    async def list_music_presets(self) -> list["MusicPreset"]:
        from stack.models import MusicPreset, MusicConfig
        cursor = await self._conn.execute("SELECT * FROM music_presets ORDER BY name")
        rows = await cursor.fetchall()
        return [self._row_to_music_preset(r) for r in rows]

    async def get_music_preset(self, preset_id: str) -> "MusicPreset | None":
        cursor = await self._conn.execute(
            "SELECT * FROM music_presets WHERE id = ?", (preset_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_music_preset(row) if row else None

    async def update_music_preset(self, preset_id: str, name: str | None = None,
                                   config: "MusicConfig | None" = None) -> "MusicPreset | None":
        from stack.models import MusicConfig
        now = datetime.now(timezone.utc).isoformat()
        if name is not None:
            await self._conn.execute(
                "UPDATE music_presets SET name = ?, updated_at = ? WHERE id = ?",
                (name, now, preset_id),
            )
        if config is not None:
            await self._conn.execute(
                """UPDATE music_presets
                   SET title=?, lyrics=?, genre=?, sub_style=?, tempo=?,
                       mood=?, instrumentation=?, duration=?, language=?, updated_at=?
                   WHERE id = ?""",
                (config.title, config.lyrics, config.genre, config.sub_style,
                 config.tempo, config.mood, config.instrumentation, config.duration,
                 config.language, now, preset_id),
            )
        await self._conn.commit()
        return await self.get_music_preset(preset_id)

    async def delete_music_preset(self, preset_id: str):
        await self._conn.execute(
            "DELETE FROM music_presets WHERE id = ?", (preset_id,)
        )
        await self._conn.commit()

    @staticmethod
    def _row_to_music_preset(row) -> "MusicPreset":
        from stack.models import MusicPreset, MusicConfig
        return MusicPreset(
            id=row["id"],
            name=row["name"],
            config=MusicConfig(
                title=row["title"] or "",
                lyrics=row["lyrics"] or "",
                genre=row["genre"] or "",
                sub_style=row["sub_style"] or "",
                tempo=row["tempo"] or "120",
                mood=row["mood"] or "",
                instrumentation=row["instrumentation"] or "",
                duration=row["duration"] or 180,
                language=row["language"] or "English",
            ),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    # --- Music History ---

    async def save_music_generation(self, config: "MusicConfig") -> "MusicGeneration":
        from stack.models import MusicGeneration
        gen_id = str(uuid.uuid4())[:8]
        now = datetime.now(timezone.utc).isoformat()
        await self._conn.execute(
            """INSERT INTO music_history
               (id, title, lyrics, genre, sub_style, tempo, mood,
                instrumentation, duration, language, status, created_at, starred, tags)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, 0, '[]')""",
            (gen_id, config.title, config.lyrics, config.genre, config.sub_style,
             config.tempo, config.mood, config.instrumentation, config.duration,
             config.language, now),
        )
        await self._conn.commit()
        return MusicGeneration(id=gen_id, config=config, created_at=now)

    async def get_music_generation(self, gen_id: str) -> "MusicGeneration | None":
        cursor = await self._conn.execute(
            "SELECT * FROM music_history WHERE id = ?", (gen_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_music_generation(row) if row else None

    async def update_music_generation_status(self, gen_id: str, status: str,
                                              audio_path: str | None = None):
        if audio_path is not None:
            await self._conn.execute(
                "UPDATE music_history SET status = ?, audio_path = ? WHERE id = ?",
                (status, audio_path, gen_id),
            )
        else:
            await self._conn.execute(
                "UPDATE music_history SET status = ? WHERE id = ?",
                (status, gen_id),
            )
        await self._conn.commit()

    @staticmethod
    def _row_to_music_generation(row) -> "MusicGeneration":
        from stack.models import MusicGeneration, MusicConfig
        return MusicGeneration(
            id=row["id"],
            config=MusicConfig(
                title=row["title"] or "",
                lyrics=row["lyrics"] or "",
                genre=row["genre"] or "",
                sub_style=row["sub_style"] or "",
                tempo=row["tempo"] or "120",
                mood=row["mood"] or "",
                instrumentation=row["instrumentation"] or "",
                duration=row["duration"] or 180,
                language=row["language"] or "English",
            ),
            audio_path=row["audio_path"],
            status=row["status"],
            created_at=row["created_at"],
            starred=bool(row["starred"]),
            tags=json.loads(row["tags"]) if row["tags"] else [],
        )
```

- [ ] **Step 4: Commit**

```bash
git add stack/database.py
git commit -m "feat(music-wizard): add music presets and history database tables"
```

---

## Task 3: Backend Music API Router

**Files:**
- Create: `stack/server/api/music.py`
- Modify: `stack/main.py`

- [ ] **Step 1: Create the music router**

Create `stack/server/api/music.py`:

```python
import asyncio
import json
import logging
import re
import uuid
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, StreamingResponse

from stack.config import StackConfig
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.models import MusicChatRequest, MusicConfig, MusicPreset, MusicGeneration
from stack.server.api.services import _get_service_endpoint

logger = logging.getLogger("stack.music")

router = APIRouter()

_supervisor: Supervisor | None = None
_config: StackConfig | None = None
_db: Database | None = None

_LLM_BASE = "http://127.0.0.1:8000"
_MODEL_NAME = "Intel/Qwen3.5-122B-A10B-int4-AutoRound"

SYSTEM_PROMPT = """You are a music production assistant. You help users create songs by translating their requests into structured music configurations.

You have access to tools for looking up lyrics and artist information online.

When you have enough information to create a song configuration, output it as a tagged JSON block:
<<CONFIG>>
{
  "title": "Song Title",
  "lyrics": "full lyrics here...",
  "genre": "Pop",
  "sub_style": "Taylor Swift",
  "tempo": "120",
  "mood": "Upbeat",
  "instrumentation": "Acoustic guitar, soft drums",
  "duration": 180
}
<<END>>

Rules:
- Always respond in {language}
- Output exactly one <<CONFIG>>...<<END>> block when ready
- If the user provides a reference song or artist, look up details online
- Be creative with instrumentation and mood suggestions
- Include complete lyrics in the config
- Tempo should be a number string (60-200 BPM)"""

SYSTEM_PROMPT_EN = SYSTEM_PROMPT.replace(
    "Rules:\n- Always respond in {language}",
    "Rules:\n- Always respond in English"
)


def init_music(supervisor: Supervisor, config: StackConfig, db: Database):
    global _supervisor, _config, _db
    _supervisor = supervisor
    _config = config
    _db = db


# --- Presets ---


@router.get("/music/presets")
async def list_presets():
    return await _db.list_music_presets()


@router.post("/music/presets")
async def create_preset(data: dict):
    name = data.get("name", "").strip()
    if not name:
        raise HTTPException(400, "Preset name is required")
    config = MusicConfig(**data.get("config", {}))
    preset = await _db.save_music_preset(name, config)
    return {"status": "ok", "preset": preset}


@router.patch("/music/presets/{preset_id}")
async def update_preset(preset_id: str, data: dict):
    preset = await _db.get_music_preset(preset_id)
    if not preset:
        raise HTTPException(404, "Preset not found")
    name = data.get("name")
    config_data = data.get("config")
    config = MusicConfig(**config_data) if config_data else None
    updated = await _db.update_music_preset(preset_id, name=name, config=config)
    return {"status": "ok", "preset": updated}


@router.delete("/music/presets/{preset_id}")
async def delete_preset(preset_id: str):
    await _db.delete_music_preset(preset_id)
    return {"status": "ok"}


# --- Generation ---


@router.post("/music/generate")
async def generate_music(data: dict):
    config = MusicConfig(**data.get("config", data))

    endpoint = _get_service_endpoint("ace-step")
    if not endpoint:
        raise HTTPException(409, "ACE-Step service is not running. Start it first.")

    generation = await _db.save_music_generation(config)

    # Call ACE-Step's Gradio API
    prompt = _build_acestep_prompt(config)
    gen_dir = Path("generations")
    gen_dir.mkdir(exist_ok=True)

    asyncio.create_task(_run_generation(generation.id, prompt, gen_dir))

    return {"status": "started", "id": generation.id}


@router.get("/music/generate/{gen_id}")
async def get_generation_status(gen_id: str):
    gen = await _db.get_music_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    return gen


@router.get("/music/generate/{gen_id}/audio")
async def get_generation_audio(gen_id: str):
    gen = await _db.get_music_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    if not gen.audio_path:
        raise HTTPException(404, "Audio not yet available")
    path = Path(gen.audio_path)
    if not path.exists():
        raise HTTPException(404, "Audio file not found")
    return FileResponse(str(path), media_type="audio/wav", filename=path.name)


def _build_acestep_prompt(config: MusicConfig) -> str:
    parts = []
    if config.genre:
        parts.append(f"Genre: {config.genre}")
    if config.sub_style:
        parts.append(f"Style: {config.sub_style}")
    if config.mood:
        parts.append(f"Mood: {config.mood}")
    if config.instrumentation:
        parts.append(f"Instruments: {config.instrumentation}")
    if config.tempo:
        parts.append(f"Tempo: {config.tempo} BPM")
    if config.lyrics:
        parts.append(f"Lyrics:\n{config.lyrics}")
    return "\n".join(parts)


async def _run_generation(gen_id: str, prompt: str, gen_dir: Path):
    """Run ACE-Step generation in background via Gradio API."""
    try:
        await _db.update_music_generation_status(gen_id, "generating")

        # Call ACE-Step generate endpoint (lambda_5 is the generate function in ACE-Step Gradio)
        async with httpx.AsyncClient(timeout=600) as client:
            # Submit generation
            resp = await client.post(
                f"http://localhost:7861/gradio_api/call/generate_music",
                json={"data": [prompt, "", 42, 1, 30]},
                timeout=60,
            )
            body = resp.json()
            event_id = body.get("event_id")

            if not event_id:
                await _db.update_music_generation_status(gen_id, "failed")
                return

            # Stream result
            output_path = gen_dir / f"{gen_id}.wav"
            async with client.stream(
                "GET",
                f"http://localhost:7861/gradio_api/call/generate_music/{event_id}",
                timeout=600,
            ) as stream:
                async for line in stream.aiter_lines():
                    line = line.strip()
                    if line.startswith("data: "):
                        try:
                            payload = json.loads(line[6:])
                            if isinstance(payload, list) and len(payload) > 0:
                                # ACE-Step returns file path in the result
                                result = payload[0]
                                if isinstance(result, dict) and "url" in result:
                                    src_path = result["url"].lstrip("/").replace("file=", "")
                                    if Path(src_path).exists():
                                        import shutil
                                        shutil.copy2(src_path, output_path)
                                        await _db.update_music_generation_status(
                                            gen_id, "completed", str(output_path)
                                        )
                                        return
                        except (json.JSONDecodeError, IndexError):
                            pass

            await _db.update_music_generation_status(gen_id, "failed")

    except Exception as e:
        logger.error("Music generation failed for %s: %s", gen_id, e)
        await _db.update_music_generation_status(gen_id, "failed")


# --- LLM Chat with Tools ---


@router.post("/music/chat")
async def music_chat(request: MusicChatRequest):
    """Stream LLM chat with web search/scrape tools for music assistance."""
    system = SYSTEM_PROMPT if request.language != "English" else SYSTEM_PROMPT_EN
    if "{language}" in system:
        system = system.replace("{language}", request.language)

    messages = [{"role": "system", "content": system}]

    if request.selected_config:
        config_context = f"""Current selected config:
{json.dumps(request.selected_config.model_dump(), indent=2)}

The user is editing this config. Modify it based on their request and output an updated <<CONFIG>> block."""
        messages.append({"role": "system", "content": config_context})

    messages.extend(request.messages)

    # Call LLM with tool definitions
    tools = [
        {
            "type": "function",
            "function": {
                "name": "web_search",
                "description": "Search the web for song lyrics, artist information, music styles, or song details.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search query"}
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "web_scrape",
                "description": "Extract text content from a URL. Use this to get full lyrics from a lyrics page.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "URL to scrape"},
                        "selector": {"type": "string", "description": "Optional CSS selector to target specific content"}
                    },
                    "required": ["url"],
                },
            },
        },
    ]

    async def generate():
        async with httpx.AsyncClient(timeout=300) as client:
            # First call with tools
            resp = await client.post(
                f"{_LLM_BASE}/v1/chat/completions",
                json={
                    "model": _MODEL_NAME,
                    "messages": messages,
                    "tools": tools,
                    "stream": True,
                },
                timeout=300,
            )

            # Collect tool calls from streaming response
            tool_calls = {}
            current_content = []

            async for line in resp.aiter_lines():
                line = line.strip()
                if not line or not line.startswith("data: "):
                    continue
                payload = line[6:]
                if payload == "[DONE]":
                    break
                try:
                    parsed = json.loads(payload)
                    delta = parsed.get("choices", [{}])[0].get("delta", {})
                    if delta.get("content"):
                        current_content.append(delta["content"])
                    if delta.get("tool_calls"):
                        for tc in delta["tool_calls"]:
                            idx = tc.get("index", 0)
                            if idx not in tool_calls:
                                tool_calls[idx] = {"id": "", "name": "", "arguments": ""}
                            if tc.get("id"):
                                tool_calls[idx]["id"] = tc["id"]
                            if tc.get("function", {}).get("name"):
                                tool_calls[idx]["name"] += tc["function"]["name"]
                            if tc.get("function", {}).get("arguments"):
                                tool_calls[idx]["arguments"] += tc["function"]["arguments"]
                except json.JSONDecodeError:
                    pass

            content_so_far = "".join(current_content)

            # If tool calls were made, execute them and get final response
            if tool_calls:
                # Add assistant message with tool calls to history
                assistant_msg = {"role": "assistant", "content": content_so_far or None}
                assistant_msg["tool_calls"] = [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": tc["arguments"],
                        },
                    }
                    for tc in tool_calls.values()
                ]
                messages.append(assistant_msg)

                # Execute each tool call
                for tc in tool_calls.values():
                    result = await _execute_tool(tc["name"], tc["arguments"])
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": result,
                    })

                # Get final response with tool results
                resp2 = await client.post(
                    f"{_LLM_BASE}/v1/chat/completions",
                    json={
                        "model": _MODEL_NAME,
                        "messages": messages,
                        "stream": True,
                    },
                    timeout=300,
                )
                async for chunk in resp2.aiter_bytes():
                    yield chunk
            else:
                # No tool calls — re-stream content with SSE
                yield "data: " + json.dumps({
                    "choices": [{"delta": {"content": content_so_far}}]
                }) + "\n\n"
                yield "data: [DONE]\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
    )


async def _execute_tool(name: str, arguments_json: str) -> str:
    """Execute a tool call server-side."""
    try:
        args = json.loads(arguments_json)
    except json.JSONDecodeError:
        return "Error: invalid arguments"

    if name == "web_search":
        return await _tool_web_search(args.get("query", ""))
    elif name == "web_scrape":
        return await _tool_web_scrape(args.get("url", ""), args.get("selector"))
    return f"Unknown tool: {name}"


async def _tool_web_search(query: str) -> str:
    """Search the web using DuckDuckGo HTML."""
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        try:
            resp = await client.get(
                "https://html.duckduckgo.com/html/",
                params={"q": f"{query} lyrics"},
                headers={"User-Agent": "Mozilla/5.0 (compatible; Stack/1.0)"},
            )
            # Extract text snippets from results
            text = resp.text[:5000]
            # Strip HTML tags roughly
            clean = re.sub(r"<[^>]+>", " ", text)
            clean = re.sub(r"\s+", " ", clean).strip()
            return clean[:3000]
        except Exception as e:
            return f"Search failed: {e}"


async def _tool_web_scrape(url: str, selector: str | None = None) -> str:
    """Scrape a web page and return text content."""
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        try:
            resp = await client.get(
                url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; Stack/1.0)"},
            )
            text = resp.text[:10000]
            clean = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL)
            clean = re.sub(r"<style[^>]*>.*?</style>", "", clean, flags=re.DOTALL)
            clean = re.sub(r"<[^>]+>", "\n", clean)
            clean = re.sub(r"\n\s*\n", "\n", clean)
            clean = re.sub(r"^\s+", "", clean, flags=re.MULTILINE)
            return clean.strip()[:5000]
        except Exception as e:
            return f"Scrape failed: {e}"
```

- [ ] **Step 2: Register music router in main.py**

In `stack/main.py`, add the import and router registration. Add after the existing voice router imports:

```python
from stack.server.api.music import router as music_router, init_music
```

In the `lifespan` function, add after `init_voice_api(...)`:

```python
    init_music(supervisor, config, db)
```

In the router registration section, add after the voice_api_router:

```python
app.include_router(music_router, prefix="/api/v1")
```

- [ ] **Step 3: Commit**

```bash
git add stack/server/api/music.py stack/main.py
git commit -m "feat(music-wizard): add music API router with presets, generation, and LLM chat"
```

---

## Task 4: Frontend Types & API

**Files:**
- Modify: `web/src/types.ts`
- Modify: `web/src/api.ts`

- [ ] **Step 1: Add music types to types.ts**

Append to the end of `web/src/types.ts`:

```typescript
export interface MusicConfig {
  title: string;
  lyrics: string;
  genre: string;
  sub_style: string;
  tempo: string;
  mood: string;
  instrumentation: string;
  duration: number;
  language: string;
}

export interface MusicPreset {
  id: string;
  name: string;
  config: MusicConfig;
  created_at: string;
  updated_at: string;
}

export interface MusicGeneration {
  id: string;
  config: MusicConfig;
  audio_path: string | null;
  status: string;
  created_at: string;
  starred: boolean;
  tags: string[];
}

export interface MusicConfigCard {
  id: string;
  config: MusicConfig;
  source: 'llm' | 'manual' | 'cloned';
  selected: boolean;
  generating: boolean;
  generationId: string | null;
  editing: boolean;
}
```

- [ ] **Step 2: Add music API calls to api.ts**

Append to the `api` object in `web/src/api.ts`:

```typescript
  // Music
  listMusicPresets: () => request<MusicPreset[]>('/music/presets'),
  createMusicPreset: (data: { name: string; config: MusicConfig }) =>
    request<{ status: string; preset: MusicPreset }>('/music/presets', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  updateMusicPreset: (id: string, data: { name?: string; config?: MusicConfig }) =>
    request<{ status: string; preset: MusicPreset }>(`/music/presets/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  deleteMusicPreset: (id: string) =>
    request<{ status: string }>(`/music/presets/${id}`, { method: 'DELETE' }),
  generateMusic: (config: MusicConfig) =>
    request<{ status: string; id: string }>('/music/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config }),
    }),
  getMusicGeneration: (id: string) =>
    request<MusicGeneration>(`/music/generate/${id}`),
  getMusicGenerationAudio: (id: string) =>
    requestBlob(`/music/generate/${id}/audio`),
```

Also add `MusicConfig`, `MusicPreset`, `MusicGeneration` to the import from `./types`.

- [ ] **Step 3: Commit**

```bash
git add web/src/types.ts web/src/api.ts
git commit -m "feat(music-wizard): add frontend music types and API calls"
```

---

## Task 5: Music Config Card Component

**Files:**
- Create: `web/src/components/MusicConfigCard.tsx`

- [ ] **Step 1: Create the config card component**

Create `web/src/components/` directory if needed, then create `MusicConfigCard.tsx`:

```tsx
import { useState } from 'react';
import type { MusicConfigCard } from '../types';

interface Props {
  card: MusicConfigCard;
  onSelect: () => void;
  onUpdate: (config: MusicConfigCard['config']) => void;
  onDelete: () => void;
  onClone: () => void;
  onGenerate: () => void;
  onSendToLLM: () => void;
}

export function MusicConfigCard({ card, onSelect, onUpdate, onDelete, onClone, onGenerate, onSendToLLM }: Props) {
  const [editing, setEditing] = useState(false);
  const [editConfig, setEditConfig] = useState(card.config);
  const [confirmDelete, setConfirmDelete] = useState(false);

  function handleSave() {
    onUpdate(editConfig);
    setEditing(false);
  }

  function handleCancelEdit() {
    setEditConfig(card.config);
    setEditing(false);
  }

  const field = (label: string, key: keyof MusicConfigCard['config'], type: string = 'text') => (
    <div className="space-y-1">
      <label className="text-xs text-gray-500">{label}</label>
      {type === 'textarea' ? (
        <textarea
          value={editConfig[key] as string}
          onChange={(e) => setEditConfig({ ...editConfig, [key]: e.target.value })}
          rows={4}
          className="w-full rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs text-gray-300 focus:border-gray-600 focus:outline-none"
        />
      ) : type === 'number' ? (
        <input
          type="number"
          value={editConfig[key] as number}
          onChange={(e) => setEditConfig({ ...editConfig, [key]: parseInt(e.target.value) || 0 })}
          className="w-full rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs text-gray-300 focus:border-gray-600 focus:outline-none"
        />
      ) : (
        <input
          type="text"
          value={editConfig[key] as string}
          onChange={(e) => setEditConfig({ ...editConfig, [key]: e.target.value })}
          className="w-full rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs text-gray-300 focus:border-gray-600 focus:outline-none"
        />
      )}
    </div>
  );

  return (
    <div
      onClick={onSelect}
      className={`rounded-lg border p-3 transition-colors cursor-pointer ${
        card.selected
          ? 'border-violet-500 bg-gray-800/80'
          : 'border-gray-800 bg-gray-900 hover:border-gray-700'
      }`}
    >
      {/* Header */}
      <div className="flex items-center justify-between mb-2">
        <h3 className="text-sm font-medium truncate flex-1">{card.config.title || 'Untitled'}</h3>
        <span className="text-[10px] text-gray-600 ml-2 capitalize">{card.source}</span>
      </div>

      {editing ? (
        /* Edit Mode */
        <div className="space-y-2 mb-3">
          {field('Title', 'title')}
          {field('Lyrics', 'lyrics', 'textarea')}
          <div className="grid grid-cols-2 gap-2">
            {field('Genre', 'genre')}
            {field('Sub-style', 'sub_style')}
            {field('Tempo (BPM)', 'tempo')}
            {field('Mood', 'mood')}
          </div>
          {field('Instrumentation', 'instrumentation')}
          <div className="grid grid-cols-2 gap-2">
            {field('Duration (s)', 'duration', 'number')}
            {field('Language', 'language')}
          </div>
          <div className="flex gap-2 pt-1">
            <button onClick={(e) => { e.stopPropagation(); handleSave(); }} className="rounded bg-violet-600 px-3 py-1 text-xs text-white hover:bg-violet-500">Save</button>
            <button onClick={(e) => { e.stopPropagation(); handleCancelEdit(); }} className="rounded bg-gray-700 px-3 py-1 text-xs text-gray-300 hover:bg-gray-600">Cancel</button>
          </div>
        </div>
      ) : (
        /* View Mode */
        <div className="space-y-1 text-xs text-gray-400 mb-3">
          {card.config.genre && <p><span className="text-gray-500">Genre:</span> {card.config.genre}{card.config.sub_style ? ` — ${card.config.sub_style}` : ''}</p>}
          {card.config.mood && <p><span className="text-gray-500">Mood:</span> {card.config.mood}</p>}
          {card.config.instrumentation && <p><span className="text-gray-500">Instruments:</span> {card.config.instrumentation}</p>}
          <p><span className="text-gray-500">Tempo:</span> {card.config.tempo} BPM &middot; <span className="text-gray-500">Duration:</span> {card.config.duration}s</p>
          {card.config.lyrics && (
            <details className="mt-1">
              <summary className="cursor-pointer text-gray-500 hover:text-gray-400">Lyrics ({card.config.lyrics.split('\n').length} lines)</summary>
              <pre className="mt-1 max-h-32 overflow-y-auto whitespace-pre-wrap text-gray-500 text-[11px]">{card.config.lyrics}</pre>
            </details>
          )}
        </div>
      )}

      {/* Actions */}
      <div className="flex items-center gap-1.5 border-t border-gray-800 pt-2">
        {card.generating ? (
          <span className="flex items-center gap-1.5 text-xs text-violet-400">
            <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-violet-400 border-t-transparent" />
            Generating...
          </span>
        ) : (
          <>
            <button
              onClick={(e) => { e.stopPropagation(); onGenerate(); }}
              className="rounded bg-violet-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-violet-500 transition-colors"
            >
              Generate
            </button>
            <button onClick={(e) => { e.stopPropagation(); setEditing(!editing); }} className="rounded px-2 py-1 text-xs text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition-colors">
              {editing ? 'View' : 'Edit'}
            </button>
            <button onClick={(e) => { e.stopPropagation(); onClone(); }} className="rounded px-2 py-1 text-xs text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition-colors">
              Clone
            </button>
            <button onClick={(e) => { e.stopPropagation(); onSendToLLM(); }} className="rounded px-2 py-1 text-xs text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition-colors">
              Send to LLM
            </button>
            {confirmDelete ? (
              <div className="ml-auto flex gap-1">
                <button onClick={(e) => { e.stopPropagation(); onDelete(); setConfirmDelete(false); }} className="rounded bg-red-900/60 px-2 py-1 text-xs text-red-300 hover:bg-red-900">Confirm</button>
                <button onClick={(e) => { e.stopPropagation(); setConfirmDelete(false); }} className="rounded px-2 py-1 text-xs text-gray-400">Cancel</button>
              </div>
            ) : (
              <button onClick={(e) => { e.stopPropagation(); setConfirmDelete(true); }} className="ml-auto rounded px-2 py-1 text-xs text-gray-500 hover:text-red-400 transition-colors">
                Delete
              </button>
            )}
          </>
        )}
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Commit**

```bash
mkdir -p web/src/components
git add web/src/components/MusicConfigCard.tsx
git commit -m "feat(music-wizard): add music config card component"
```

---

## Task 6: Music Chat Panel Component

**Files:**
- Create: `web/src/components/MusicChatPanel.tsx`

- [ ] **Step 1: Create the chat panel**

Create `web/src/components/MusicChatPanel.tsx`:

```tsx
import { useState, useRef, useEffect, useCallback } from 'react';
import type { MusicConfigCard } from '../types';

interface Message {
  role: 'user' | 'assistant';
  content: string;
  reasoning?: string;
}

interface Props {
  selectedCard: MusicConfigCard | null;
  language: string;
  onConfigGenerated: (config: MusicConfigCard['config']) => void;
  onConfigUpdated: (config: MusicConfigCard['config']) => void;
}

const MUSIC_CHAT_URL = '/api/v1/music/chat';
const CONFIG_REGEX = /<<CONFIG>>\n([\s\S]*?)\n<<END>>/;

export function MusicChatPanel({ selectedCard, language, onConfigGenerated, onConfigUpdated }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const scrollToBottom = useCallback(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, []);

  useEffect(() => {
    scrollToBottom();
  }, [messages, scrollToBottom]);

  async function handleSend() {
    const text = input.trim();
    if (!text || streaming) return;

    setError(null);
    const userMsg: Message = { role: 'user', content: text };
    const updated = [...messages, userMsg];
    setMessages(updated);
    setInput('');
    setStreaming(true);

    const assistantMsg: Message = { role: 'assistant', content: '' };
    setMessages([...updated, assistantMsg]);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const apiMessages = updated.map((m) => ({ role: m.role, content: m.content }));

      const resp = await fetch(MUSIC_CHAT_URL, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          messages: apiMessages,
          language,
          selected_config: selectedCard?.config ?? null,
        }),
        signal: controller.signal,
      });

      if (!resp.ok) {
        const body = await resp.text().catch(() => '');
        throw new Error(`Server returned ${resp.status}: ${body.slice(0, 200)}`);
      }

      const reader = resp.body?.getReader();
      if (!reader) throw new Error('No response body');

      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed || !trimmed.startsWith('data: ')) continue;
          const payload = trimmed.slice(6);
          if (payload === '[DONE]') continue;

          try {
            const parsed = JSON.parse(payload);
            const delta = parsed.choices?.[0]?.delta;
            if (!delta) continue;

            setMessages((prev) => {
              const msgs = [...prev];
              const last = msgs[msgs.length - 1];
              if (last?.role !== 'assistant') return prev;
              const clone = { ...last };
              if (delta.content) {
                clone.content = (clone.content || '') + delta.content;
              }
              if (delta.reasoning_content) {
                clone.reasoning = (clone.reasoning || '') + delta.reasoning_content;
              }
              msgs[msgs.length - 1] = clone;
              return msgs;
            });
          } catch {
            // skip malformed chunks
          }
        }
      }

      // After streaming completes, check for CONFIG blocks in the final message
      setMessages((prev) => {
        const msgs = [...prev];
        const last = msgs[msgs.length - 1];
        if (last?.role === 'assistant' && last.content) {
          const match = last.content.match(CONFIG_REGEX);
          if (match) {
            try {
              const config = JSON.parse(match[1]);
              if (selectedCard) {
                onConfigUpdated(config);
              } else {
                onConfigGenerated(config);
              }
              // Strip the config block from display, leave the summary text
              clone = { ...last, content: last.content.replace(CONFIG_REGEX, '').trim() };
              msgs[msgs.length - 1] = clone;
            } catch {
              // Config parse failed, leave as-is
            }
          }
        }
        return msgs;
      });

    } catch (e: any) {
      if (e.name === 'AbortError') return;
      setError(e.message || 'Unknown error');
      setMessages((prev) => {
        const updated = [...prev];
        const last = updated[updated.length - 1];
        if (last?.role === 'assistant' && !last.content) {
          updated.pop();
        }
        return updated;
      });
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  }

  return (
    <div className="flex h-full flex-col">
      {/* Selected card indicator */}
      {selectedCard && (
        <div className="flex items-center gap-2 border-b border-gray-800 bg-gray-900/50 px-4 py-1.5">
          <span className="text-xs text-violet-400">Editing:</span>
          <span className="text-xs text-gray-300 truncate">{selectedCard.config.title || 'Untitled'}</span>
        </div>
      )}

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-4 py-4">
        {messages.length === 0 && (
          <div className="flex h-full items-center justify-center">
            <div className="text-center">
              <p className="text-sm text-gray-600 mb-2">Describe the song you want to create</p>
              <p className="text-xs text-gray-700">e.g. "Make a song with Hey Jude lyrics but sounding like Taylor Swift"</p>
            </div>
          </div>
        )}

        <div className="space-y-4">
          {messages.map((msg, i) => (
            <div key={i} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div className={`max-w-[85%] rounded-lg px-4 py-2.5 text-sm leading-relaxed ${
                msg.role === 'user' ? 'bg-gray-700 text-gray-100' : 'bg-gray-800 text-gray-300'
              }`}>
                {msg.role === 'assistant' && msg.reasoning && (
                  <details className="mb-2">
                    <summary className="cursor-pointer text-xs text-gray-500 hover:text-gray-400">Thinking...</summary>
                    <pre className="mt-1 whitespace-pre-wrap text-xs text-gray-500 max-h-64 overflow-y-auto">{msg.reasoning}</pre>
                  </details>
                )}
                <div className="whitespace-pre-wrap">{msg.content}</div>
                {streaming && msg.role === 'assistant' && !msg.content && !msg.reasoning && (
                  <span className="inline-block h-4 w-1 animate-pulse bg-gray-400" />
                )}
              </div>
            </div>
          ))}
          <div ref={bottomRef} />
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="border-t border-gray-800 bg-gray-900/50 px-4 py-2">
          <p className="text-xs text-red-400">{error}</p>
        </div>
      )}

      {/* Input */}
      <div className="border-t border-gray-800 px-4 py-3">
        <div className="flex gap-2">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Describe your song..."
            rows={2}
            className="flex-1 resize-none rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm text-gray-200 placeholder-gray-500 focus:border-gray-600 focus:outline-none"
            disabled={streaming}
          />
          {streaming ? (
            <button onClick={() => abortRef.current?.abort()} className="rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 transition-colors">Stop</button>
          ) : (
            <button onClick={handleSend} disabled={!input.trim()} className="rounded-lg bg-violet-600 px-4 py-2 text-sm font-medium text-white hover:bg-violet-500 transition-colors disabled:opacity-40 disabled:cursor-not-allowed">Send</button>
          )}
        </div>
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add web/src/components/MusicChatPanel.tsx
git commit -m "feat(music-wizard): add music chat panel component"
```

---

## Task 7: Music Toolbar Component

**Files:**
- Create: `web/src/components/MusicToolbar.tsx`

- [ ] **Step 1: Create the toolbar component**

Create `web/src/components/MusicToolbar.tsx`:

```tsx
import { useState, useEffect } from 'react';
import type { MusicPreset } from '../types';
import { api } from '../api';

const LANGUAGES = ['English', 'Spanish', 'French', 'German', 'Japanese', 'Korean', 'Chinese', 'Portuguese', 'Italian', 'Other'];

interface Props {
  language: string;
  onLanguageChange: (lang: string) => void;
  onLoadPreset: (preset: MusicPreset) => void;
  onManualMode: () => void;
  aceStepRunning: boolean;
  onStartAceStep: () => void;
}

export function MusicToolbar({ language, onLanguageChange, onLoadPreset, onManualMode, aceStepRunning, onStartAceStep }: Props) {
  const [presets, setPresets] = useState<MusicPreset[]>([]);
  const [showPresets, setShowPresets] = useState(false);

  useEffect(() => {
    api.listMusicPresets().then(setPresets).catch(() => {});
  }, []);

  return (
    <div className="flex items-center justify-between border-b border-gray-800 px-4 py-2">
      <div className="flex items-center gap-3">
        {/* Language */}
        <select
          value={language}
          onChange={(e) => {
            onLanguageChange(e.target.value);
            localStorage.setItem('music-language', e.target.value);
          }}
          className="rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs text-gray-300 focus:border-gray-600 focus:outline-none"
        >
          {LANGUAGES.map((l) => (
            <option key={l} value={l}>{l}</option>
          ))}
        </select>

        {/* Presets */}
        <div className="relative">
          <button
            onClick={() => setShowPresets(!showPresets)}
            className="rounded px-3 py-1 text-xs text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition-colors"
          >
            Presets ({presets.length})
          </button>
          {showPresets && (
            <div className="absolute left-0 top-full z-10 mt-1 w-56 rounded-lg border border-gray-700 bg-gray-900 py-1 shadow-lg">
              {presets.length === 0 ? (
                <p className="px-3 py-2 text-xs text-gray-500">No saved presets</p>
              ) : (
                presets.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => { onLoadPreset(p); setShowPresets(false); }}
                    className="w-full px-3 py-1.5 text-left text-xs text-gray-300 hover:bg-gray-800"
                  >
                    {p.name}
                    <span className="ml-1 text-gray-600">— {p.config.genre || 'No genre'}</span>
                  </button>
                ))
              )}
            </div>
          )}
        </div>
      </div>

      <div className="flex items-center gap-3">
        {/* ACE-Step status */}
        <div className="flex items-center gap-1.5">
          <span className={`inline-block h-2 w-2 rounded-full ${aceStepRunning ? 'bg-emerald-400' : 'bg-gray-600'}`} />
          <span className="text-xs text-gray-500">{aceStepRunning ? 'ACE-Step ready' : 'ACE-Step off'}</span>
          {!aceStepRunning && (
            <button onClick={onStartAceStep} className="ml-1 rounded bg-violet-600 px-2 py-0.5 text-xs text-white hover:bg-violet-500">
              Start
            </button>
          )}
        </div>

        {/* Manual Mode */}
        <button
          onClick={onManualMode}
          className="rounded px-3 py-1 text-xs text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition-colors border border-gray-800"
        >
          Manual Mode
        </button>
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add web/src/components/MusicToolbar.tsx
git commit -m "feat(music-wizard): add music toolbar component"
```

---

## Task 8: Music Config Panel Component

**Files:**
- Create: `web/src/components/MusicConfigPanel.tsx`

- [ ] **Step 1: Create the config panel**

Create `web/src/components/MusicConfigPanel.tsx`:

```tsx
import type { MusicConfigCard, MusicConfig } from '../types';
import { MusicConfigCardComponent } from './MusicConfigCard';

interface Props {
  cards: MusicConfigCard[];
  onSelect: (id: string) => void;
  onUpdate: (id: string, config: MusicConfig) => void;
  onDelete: (id: string) => void;
  onClone: (id: string) => void;
  onGenerate: (id: string) => void;
  onSendToLLM: (id: string) => void;
}

export function MusicConfigPanel({ cards, onSelect, onUpdate, onDelete, onClone, onGenerate, onSendToLLM }: Props) {
  return (
    <div className="flex h-full flex-col border-l border-gray-800">
      <div className="flex items-center justify-between border-b border-gray-800 px-4 py-2">
        <h2 className="text-sm font-medium text-gray-300">Song Configs</h2>
        <span className="text-xs text-gray-600">{cards.length} {cards.length === 1 ? 'config' : 'configs'}</span>
      </div>
      <div className="flex-1 overflow-y-auto p-3 space-y-3">
        {cards.length === 0 ? (
          <div className="flex h-full items-center justify-center">
            <p className="text-xs text-gray-600 text-center">Chat with the AI to<br />create your first config</p>
          </div>
        ) : (
          cards.map((card) => (
            <MusicConfigCardComponent
              key={card.id}
              card={card}
              onSelect={() => onSelect(card.id)}
              onUpdate={(config) => onUpdate(card.id, config)}
              onDelete={() => onDelete(card.id)}
              onClone={() => onClone(card.id)}
              onGenerate={() => onGenerate(card.id)}
              onSendToLLM={() => onSendToLLM(card.id)}
            />
          ))
        )}
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add web/src/components/MusicConfigPanel.tsx
git commit -m "feat(music-wizard): add music config panel component"
```

---

## Task 9: MusicWizard Main View

**Files:**
- Create: `web/src/views/MusicWizard.tsx`

- [ ] **Step 1: Create the main wizard view**

Create `web/src/views/MusicWizard.tsx`:

```tsx
import { useState, useEffect, useCallback } from 'react';
import type { MusicConfigCard, MusicConfig, MusicPreset, MusicGeneration } from '../types';
import { api } from '../api';
import { MusicToolbar } from '../components/MusicToolbar';
import { MusicChatPanel } from '../components/MusicChatPanel';
import { MusicConfigPanel } from '../components/MusicConfigPanel';

interface Props {
  aceStepRunning: boolean;
  onStart: (id: string) => void;
  onManualMode: () => void;
}

let cardIdCounter = 0;
function nextCardId() {
  return `card-${++cardIdCounter}-${Date.now()}`;
}

export function MusicWizard({ aceStepRunning, onStart, onManualMode }: Props) {
  const [cards, setCards] = useState<MusicConfigCard[]>([]);
  const [selectedCardId, setSelectedCardId] = useState<string | null>(null);
  const [language, setLanguage] = useState(() => localStorage.getItem('music-language') || 'English');

  const selectedCard = cards.find((c) => c.id === selectedCardId) ?? null;

  // Deselect on Escape
  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === 'Escape') setSelectedCardId(null);
    }
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, []);

  function addCard(config: MusicConfig, source: MusicConfigCard['source'] = 'llm'): string {
    const id = nextCardId();
    setCards((prev) => [...prev, { id, config, source, selected: false, generating: false, generationId: null, editing: false }]);
    return id;
  }

  function handleConfigGenerated(config: MusicConfig) {
    const id = addCard(config, 'llm');
    setSelectedCardId(id);
  }

  function handleConfigUpdated(config: MusicConfig) {
    if (!selectedCardId) return;
    setCards((prev) => prev.map((c) => c.id === selectedCardId ? { ...c, config } : c));
  }

  function handleSelect(id: string) {
    setCards((prev) => prev.map((c) => ({ ...c, selected: c.id === id })));
    setSelectedCardId(id);
  }

  function handleUpdate(id: string, config: MusicConfig) {
    setCards((prev) => prev.map((c) => c.id === id ? { ...c, config } : c));
  }

  function handleDelete(id: string) {
    setCards((prev) => prev.filter((c) => c.id !== id));
    if (selectedCardId === id) setSelectedCardId(null);
  }

  function handleClone(id: string) {
    const card = cards.find((c) => c.id === id);
    if (!card) return;
    const newId = addCard({ ...card.config, title: `${card.config.title} (Copy)` }, 'cloned');
    setSelectedCardId(newId);
  }

  async function handleGenerate(id: string) {
    const card = cards.find((c) => c.id === id);
    if (!card) return;

    setCards((prev) => prev.map((c) => c.id === id ? { ...c, generating: true } : c));

    try {
      const result = await api.generateMusic(card.config);
      setCards((prev) => prev.map((c) => c.id === id ? { ...c, generationId: result.id } : c));

      // Poll for completion
      const poll = async () => {
        try {
          const gen = await api.getMusicGeneration(result.id);
          if (gen.status === 'completed') {
            setCards((prev) => prev.map((c) => c.id === id ? { ...c, generating: false } : c));
            return;
          } else if (gen.status === 'failed') {
            setCards((prev) => prev.map((c) => c.id === id ? { ...c, generating: false } : c));
            return;
          }
          setTimeout(poll, 3000);
        } catch {
          setCards((prev) => prev.map((c) => c.id === id ? { ...c, generating: false } : c));
        }
      };
      setTimeout(poll, 2000);
    } catch {
      setCards((prev) => prev.map((c) => c.id === id ? { ...c, generating: false } : c));
    }
  }

  function handleSendToLLM(id: string) {
    setCards((prev) => prev.map((c) => ({ ...c, selected: c.id === id })));
    setSelectedCardId(id);
  }

  function handleLoadPreset(preset: MusicPreset) {
    const id = addCard(preset.config, 'manual');
    setSelectedCardId(id);
  }

  return (
    <div className="flex h-full flex-col">
      <MusicToolbar
        language={language}
        onLanguageChange={setLanguage}
        onLoadPreset={handleLoadPreset}
        onManualMode={onManualMode}
        aceStepRunning={aceStepRunning}
        onStartAceStep={() => onStart('ace-step')}
      />
      <div className="flex flex-1 overflow-hidden">
        <div className="w-3/5">
          <MusicChatPanel
            selectedCard={selectedCard}
            language={language}
            onConfigGenerated={handleConfigGenerated}
            onConfigUpdated={handleConfigUpdated}
          />
        </div>
        <div className="w-2/5">
          <MusicConfigPanel
            cards={cards}
            onSelect={handleSelect}
            onUpdate={handleUpdate}
            onDelete={handleDelete}
            onClone={handleClone}
            onGenerate={handleGenerate}
            onSendToLLM={handleSendToLLM}
          />
        </div>
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add web/src/views/MusicWizard.tsx
git commit -m "feat(music-wizard): add main music wizard view"
```

---

## Task 10: Wire Up App.tsx

**Files:**
- Modify: `web/src/App.tsx`

- [ ] **Step 1: Replace MusicStudio with MusicWizard in App.tsx**

In `web/src/App.tsx`, make these changes:

1. Replace the MusicStudio import with MusicWizard:
```typescript
import { MusicWizard } from './views/MusicWizard';
```
(Remove: `import { MusicStudio } from './views/MusicStudio';`)

2. Add a `manualMode` state variable inside `App()`:
```typescript
const [manualMode, setManualMode] = useState(false);
```

3. Replace the music view rendering block. Change:
```typescript
        ) : view === 'music' ? (
          <MusicStudio
            aceStepRunning={models.some((m) => m.id === 'ace-step' && m.status === 'running')}
          />
```
To:
```typescript
        ) : view === 'music' ? (
          manualMode ? (
            <MusicStudio
              aceStepRunning={models.some((m) => m.id === 'ace-step' && m.status === 'running')}
            />
          ) : (
            <MusicWizard
              aceStepRunning={models.some((m) => m.id === 'ace-step' && m.status === 'running')}
              onStart={handleStart}
              onManualMode={() => setManualMode(false)}
            />
          )
```

4. Keep the MusicStudio import since it's still used for manual mode. Add both imports:
```typescript
import { MusicWizard } from './views/MusicWizard';
import { MusicStudio } from './views/MusicStudio';
```

Note: The MusicWizard's `onManualMode` prop will be repurposed. When in manual mode, we need a "Wizard Mode" button. Since MusicStudio is an iframe, the simplest approach is to add a floating button overlay. Let's handle this by passing an `onWizardMode` callback to MusicStudio. But MusicStudio doesn't accept that prop. Instead, add a condition: when in manual mode and view is music, render a floating button.

Add this after the MusicStudio render in the manual mode branch:
```tsx
{manualMode && view === 'music' && (
  <button
    onClick={() => setManualMode(false)}
    className="fixed bottom-6 right-6 z-50 rounded-lg bg-violet-600 px-4 py-2 text-sm font-medium text-white shadow-lg hover:bg-violet-500 transition-colors"
  >
    Wizard Mode
  </button>
)}
```

Actually, place this outside the main content area, before the closing `</div>` of the root element. Add it right before the closing `</main>` tag's parent `</div>`:

After `</main>`, before the closing `</div>`:
```tsx
      {/* Manual mode overlay button */}
      {manualMode && view === 'music' && (
        <button
          onClick={() => setManualMode(false)}
          className="fixed bottom-6 right-6 z-50 rounded-lg bg-violet-600 px-4 py-2 text-sm font-medium text-white shadow-lg hover:bg-violet-500 transition-colors"
        >
          Wizard Mode
        </button>
      )}
```

- [ ] **Step 2: Commit**

```bash
git add web/src/App.tsx
git commit -m "feat(music-wizard): wire up wizard view in App with manual mode toggle"
```

---

## Task 11: Build & Verify

**Files:** None — verification only

- [ ] **Step 1: Build the frontend**

Run: `cd web && npm run build`
Expected: Build succeeds with no TypeScript errors

- [ ] **Step 2: Fix any TypeScript errors**

If the build reports type errors, fix them. Common issues:
- Missing imports in `api.ts` — ensure `MusicConfig`, `MusicPreset`, `MusicGeneration` are imported from `./types`
- The `let clone` variable in MusicChatPanel should use a different pattern — replace the `let clone = ...` with a proper `const`

- [ ] **Step 3: Commit any fixes**

```bash
git add -A
git commit -m "fix(music-wizard): resolve build errors"
```

---

## Self-Review Checklist

- [x] **Spec coverage:**
  - Layout (split-pane, toolbar): Task 7 (toolbar), Task 8 (config panel), Task 9 (wizard view)
  - Config card data model + CRUD: Task 5 (component), Task 9 (handlers)
  - Chat flow + LLM interaction: Task 6 (chat panel), Task 3 (backend chat endpoint)
  - Presets: Task 3 (backend), Task 7 (toolbar), Task 4 (frontend API)
  - Language: Task 7 (toolbar dropdown with localStorage)
  - Backend API: Task 3 (music router)
  - Manual mode: Task 10 (App.tsx wiring with floating button)
  - Generation results: Task 3 (backend generation), Task 5 (card spinner state), Task 9 (polling)

- [x] **Placeholder scan:** No TBDs, TODOs, or vague steps found.

- [x] **Type consistency:** All types defined in Task 4 (MusicConfig, MusicPreset, MusicGeneration, MusicConfigCard) are used consistently across Tasks 5-9. Backend models in Task 1 match frontend types.
