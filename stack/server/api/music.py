import asyncio
import json
import logging
import re
import shutil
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
  "duration": 180,
  "language": "English"
}
<<END>>

Rules:
- Always respond in English
- Output exactly one <<CONFIG>>...<<END>> block when ready
- If the user provides a reference song or artist, look up details online
- Be creative with instrumentation and mood suggestions
- Include complete lyrics in the config
- Tempo should be a number string (60-200 BPM)"""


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

    try:
        endpoint = _get_service_endpoint("ace-step")
    except Exception:
        endpoint = None
    if not endpoint:
        raise HTTPException(409, "ACE-Step service is not running. Start it first.")

    generation = await _db.save_music_generation(config)

    prompt = _build_acestep_prompt(config)
    gen_dir = Path("generations")
    gen_dir.mkdir(exist_ok=True)

    asyncio.create_task(_run_generation(generation.id, prompt, gen_dir, endpoint))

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


async def _run_generation(gen_id: str, prompt: str, gen_dir: Path, acestep_base: str):
    """Run ACE-Step generation in background via Gradio API."""
    try:
        await _db.update_music_generation_status(gen_id, "generating")

        async with httpx.AsyncClient(timeout=600) as client:
            resp = await client.post(
                f"{acestep_base}/gradio_api/call/generate_music",
                json={"data": [prompt, "", 42, 1, 30]},
                timeout=60,
            )
            body = resp.json()
            event_id = body.get("event_id")

            if not event_id:
                await _db.update_music_generation_status(gen_id, "failed")
                return

            output_path = gen_dir / f"{gen_id}.wav"
            async with client.stream(
                "GET",
                f"{acestep_base}/gradio_api/call/generate_music/{event_id}",
                timeout=600,
            ) as stream:
                async for line in stream.aiter_lines():
                    line = line.strip()
                    if line.startswith("data: "):
                        try:
                            payload = json.loads(line[6:])
                            if isinstance(payload, list) and len(payload) > 0:
                                result = payload[0]
                                if isinstance(result, dict) and "url" in result:
                                    src_path = result["url"].lstrip("/").replace("file=", "")
                                    if Path(src_path).exists():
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
    system = SYSTEM_PROMPT.replace("Always respond in English", f"Always respond in {request.language}")

    messages = [{"role": "system", "content": system}]

    if request.selected_config:
        config_context = f"""Current selected config:
{json.dumps(request.selected_config.model_dump(), indent=2)}

The user is editing this config. Modify it based on their request and output an updated <<CONFIG>> block."""
        messages.append({"role": "system", "content": config_context})

    messages.extend(request.messages)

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

            if tool_calls:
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

                for tc in tool_calls.values():
                    result = await _execute_tool(tc["name"], tc["arguments"])
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": result,
                    })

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
                yield "data: " + json.dumps({
                    "choices": [{"delta": {"content": content_so_far}}]
                }) + "\n\n"
                yield "data: [DONE]\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
    )


async def _execute_tool(name: str, arguments_json: str) -> str:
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
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        try:
            resp = await client.get(
                "https://html.duckduckgo.com/html/",
                params={"q": f"{query} lyrics"},
                headers={"User-Agent": "Mozilla/5.0 (compatible; Stack/1.0)"},
            )
            text = resp.text[:5000]
            clean = re.sub(r"<[^>]+>", " ", text)
            clean = re.sub(r"\s+", " ", clean).strip()
            return clean[:3000]
        except Exception as e:
            return f"Search failed: {e}"


async def _tool_web_scrape(url: str, selector: str | None = None) -> str:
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
