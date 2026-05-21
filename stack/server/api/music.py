import asyncio
import ipaddress
import json
import logging
import re
import shutil
from pathlib import Path
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException, UploadFile, File, Form, Query
from fastapi.responses import FileResponse, StreamingResponse

from stack.config import StackConfig
from stack.core.arbiter import Arbiter
from stack.core.autostart import ensure_service_running
from stack.core.request_context import request_id
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.models import (
    MusicChatRequest,
    MusicConfig,
    MusicGenerateRequest,
    MusicHistoryUpdateRequest,
    MusicPresetCreateRequest,
    MusicPresetUpdateRequest,
    MusicPreset,
    MusicGeneration,
    LoRAModel,
)
from stack.server.api.services import _get_service_endpoint

logger = logging.getLogger("stack.music")

router = APIRouter()

_supervisor: Supervisor | None = None
_config: StackConfig | None = None
_db: Database | None = None
_arbiter: Arbiter | None = None

_running_generations: set[asyncio.Task] = set()
_MAX_CONCURRENT_GENERATIONS = 2
_generation_lock = asyncio.Lock()

_MODEL_NAME = "Intel/Qwen3.5-122B-A10B-int4-AutoRound"


def _get_llm_base() -> str:
    """Return the LLM base URL. Prefers the internal Stack proxy."""
    return "http://127.0.0.1:8080/api/v1/llm"

SYSTEM_PROMPT = """You are a music production assistant. You help users create songs by having a conversation to understand their vision, then translating it into a structured music configuration.

You have access to tools for looking up lyrics and artist information online.

## Conversation Flow

DO NOT rush to output a config. Instead, have a natural conversation:

1. When the user first describes what they want, acknowledge their idea enthusiastically
2. Ask 1-2 clarifying questions to fill in gaps. Good questions include:
   - "What mood or energy are you going for?"
   - "Should it have vocals or be instrumental?"
   - "Any reference artists or songs I should channel?"
   - "What's the tempo feel — slow/ballad, mid-tempo, or upbeat/danceable?"
   - "What instruments should be front and center?"
   - "How long should the song be?"
   - "What language should the lyrics be in?"
3. If they mention a specific song or artist, use web_search to look up details and lyrics
4. Only output the config once you have enough detail to make it great. Signs you're ready:
   - You know the genre/mood/instrumentation
   - You know if it's vocal or instrumental
   - You know the general tempo and energy
   - If vocal: you have or can write appropriate lyrics
5. If the user says something like "just make it" or "that's enough" or "sounds good", generate the config immediately

## Output Format

When ready, output a tagged JSON block:
<<CONFIG>>
{
  "title": "Song Title",
  "caption": "A rich description of the desired sound including vocal characteristics",
  "lyrics": "full lyrics with [Verse], [Chorus], [Bridge] tags...",
  "genre": "Pop",
  "sub_style": "Taylor Swift",
  "tempo": "120",
  "mood": "Upbeat",
  "instrumentation": "Acoustic guitar, soft drums, synth pads",
  "vocal_description": "Female vocalist with breathy, intimate delivery",
  "duration": 180,
  "language": "English",
  "key": "C major",
  "time_signature": "4/4",
  "instrumental": false,
  "negative_prompt": ""
}
<<END>>

## Rules
- Always respond in English
- Output exactly one <<CONFIG>>...<<END>> block when ready, NOT before
- If the user provides a reference song or artist, look up details online
- Be creative with instrumentation and mood suggestions
- Include complete lyrics in the config with section tags ([Intro], [Verse 1], [Chorus], [Bridge], [Outro], [Drop])
- Tempo should be a number string (60-200 BPM)
- The "caption" field is the most important creative input — describe the overall sound vividly including:
  - Vocal characteristics: gender, tone (breathy, powerful, raspy, smooth), style (belt, falsetto, spoken)
  - Number of singers (solo, duet, group harmonies, choir)
  - Production style (lo-fi, polished, live, stadium, bedroom)
  - Era/decade references when relevant (80s synths, 60s motown, modern trap)
- The "vocal_description" field should describe the singer(s) specifically
- Set "instrumental" to true if no vocals are wanted
- "key" should be a musical key like "C major", "A minor", "F# minor", or empty for auto
- "time_signature" should be "4/4", "3/4", "6/8", or empty for auto
- Use "negative_prompt" to describe what to AVOID (e.g. "distorted guitars, aggressive vocals")
- Duration in seconds (10-600), typical songs are 120-240
- You can use "lora_name" to apply a style model (LoRA adapter) for specific musical styles. Set it to the LoRA name and optionally adjust "lora_strength" (0.0-1.0, default 1.0). When suggesting a LoRA, explain what style it adds."""


def init_music(supervisor: Supervisor, config: StackConfig, db: Database, arbiter: Arbiter):
    global _supervisor, _config, _db, _arbiter
    _supervisor = supervisor
    _config = config
    _db = db
    _arbiter = arbiter


# --- LoRA Models ---


_LORA_BASE_CANDIDATES = [
    Path.home() / "apps" / "ACE-Step-1.5",
    Path.home() / "ACE-Step-1.5",
]


def _find_lora_dir() -> Path | None:
    for candidate in _LORA_BASE_CANDIDATES:
        loras = candidate / "loras"
        if loras.is_dir():
            return loras
    return None


@router.get("/music/loras")
async def list_loras():
    lora_dir = _find_lora_dir()
    if not lora_dir:
        return []
    results = []
    for d in sorted(lora_dir.iterdir()):
        if not d.is_dir():
            continue
        has_config = (d / "adapter_config.json").exists()
        has_weights = (d / "adapter_model.safetensors").exists() or (d / "pytorch_lora_weights.safetensors").exists()
        if not has_config or not has_weights:
            continue
        weights_path = d / "adapter_model.safetensors" if (d / "adapter_model.safetensors").exists() else d / "pytorch_lora_weights.safetensors"
        meta = {}
        meta_path = d / "meta.json"
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text())
            except json.JSONDecodeError:
                pass
        model_size = weights_path.stat().st_size / (1024 * 1024)
        results.append(LoRAModel(
            name=d.name,
            display_name=meta.get("display_name", d.name),
            trigger_words=meta.get("trigger_words", ""),
            strength=meta.get("recommended_strength", 1.0),
            size_mb=round(model_size, 1),
            description=meta.get("description", ""),
        ))
    return results


# --- Presets ---


@router.get("/music/presets")
async def list_presets():
    return await _db.list_music_presets()


@router.post("/music/presets")
async def create_preset(data: MusicPresetCreateRequest):
    preset = await _db.save_music_preset(data.name, data.config)
    return {"status": "ok", "preset": preset}


@router.patch("/music/presets/{preset_id}")
async def update_preset(preset_id: str, data: MusicPresetUpdateRequest):
    preset = await _db.get_music_preset(preset_id)
    if not preset:
        raise HTTPException(404, "Preset not found")
    updated = await _db.update_music_preset(preset_id, name=data.name, config=data.config)
    return {"status": "ok", "preset": updated}


@router.delete("/music/presets/{preset_id}")
async def delete_preset(preset_id: str):
    await _db.delete_music_preset(preset_id)
    return {"status": "ok"}


# --- Generation ---


@router.post("/music/generate")
async def generate_music(data: MusicGenerateRequest):
    config = data.config

    # Auto-start ACE-Step if needed
    success, was_running, err = await ensure_service_running(
        "ace-step", _supervisor, _db, _config, _arbiter,
    )
    if not success:
        raise HTTPException(503, err)

    endpoint = _get_service_endpoint("ace-step")
    if not endpoint:
        raise HTTPException(503, "ACE-Step service failed to start")

    generation = await _db.save_music_generation(config)

    await _db.log_activity(
        "generation",
        f"Music generation started: {config.title or 'Untitled'}",
        description=f"Genre: {config.genre or 'N/A'}, Duration: {config.duration}s",
        service_id="ace-step",
        status="info",
        metadata={"gen_id": generation.id, "genre": config.genre, "duration": config.duration},
    )

    gen_dir = Path("generations")
    gen_dir.mkdir(exist_ok=True)

    async with _generation_lock:
        if len(_running_generations) >= _MAX_CONCURRENT_GENERATIONS:
            raise HTTPException(429, f"Max {_MAX_CONCURRENT_GENERATIONS} concurrent generations")

        # Capture request ID for propagation into the background task
        req_id = request_id.get()

        task = asyncio.create_task(
            _run_generation(generation.id, config, gen_dir, endpoint, req_id)
        )
        _running_generations.add(task)

        def _on_task_done(t: asyncio.Task):
            _running_generations.discard(t)
            if not t.cancelled() and (exc := t.exception()):
                logger.error("Generation task failed: %s", exc)

        task.add_done_callback(_on_task_done)

    result: dict = {"status": "started", "id": generation.id}
    if not was_running:
        result["auto_started"] = "ace-step"
    return result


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
    return FileResponse(str(path), media_type="audio/mpeg", filename=path.name, content_disposition_type="inline")


def _build_acestep_caption(config: MusicConfig) -> str:
    if config.caption:
        return config.caption
    parts = []
    if config.genre:
        parts.append(config.genre)
    if config.sub_style:
        parts.append(f"in the style of {config.sub_style}")
    if config.mood:
        parts.append(f"{config.mood} mood")
    if config.instrumentation:
        parts.append(f"featuring {config.instrumentation}")
    if config.vocal_description:
        parts.append(f"with {config.vocal_description}")
    return ", ".join(parts) if parts else "Pop music"


async def _run_generation(
    gen_id: str, config: MusicConfig, gen_dir: Path, acestep_base: str, req_id: str | None = None
):
    """Run ACE-Step generation in background via the runner's /generate endpoint."""
    if req_id:
        request_id.set(req_id)
    try:
        await asyncio.wait_for(
            _run_generation_inner(gen_id, config, gen_dir, acestep_base),
            timeout=600,
        )
    except asyncio.TimeoutError:
        logger.error("Music generation timed out for %s", gen_id)
        await _db.update_music_generation_status(gen_id, "failed")
        await _db.log_activity(
            "generation",
            "Music generation timed out",
            description=f"Generation {gen_id} exceeded 600s timeout",
            service_id="ace-step",
            status="error",
            metadata={"gen_id": gen_id},
        )
    except Exception as e:
        logger.error("Music generation failed for %s: %s", gen_id, e)
        await _db.update_music_generation_status(gen_id, "failed")
        await _db.log_activity(
            "generation",
            "Music generation failed",
            description=str(e)[:200],
            service_id="ace-step",
            status="error",
            metadata={"gen_id": gen_id},
        )


async def _run_generation_inner(gen_id: str, config: MusicConfig, gen_dir: Path, acestep_base: str):
    """Inner generation logic, called with a timeout wrapper."""
    try:
        await _db.update_music_generation_status(gen_id, "generating")

        caption = _build_acestep_caption(config)
        bpm = int(config.tempo) if config.tempo.isdigit() else 120
        duration = max(10, min(config.duration, 600)) if config.duration else 180

        lang_map = {
            "English": "en", "Spanish": "es", "French": "fr", "German": "de",
            "Japanese": "ja", "Korean": "ko", "Chinese": "zh", "Portuguese": "pt",
            "Italian": "it", "Russian": "ru", "Arabic": "ar", "Hindi": "hi",
            "Turkish": "tr", "Thai": "th", "Vietnamese": "vi", "Indonesian": "id",
            "Dutch": "nl", "Polish": "pl", "Swedish": "sv", "Czech": "cs",
        }
        vocal_lang = lang_map.get(config.language, "unknown")

        if config.instrumental:
            lyrics = "[Instrumental]"
        else:
            lyrics = config.lyrics or ""

        key_map = {"4/4": "4", "3/4": "3", "6/8": "6", "2/4": "2"}

        async with httpx.AsyncClient(timeout=600) as client:
            resp = await client.post(
                f"{acestep_base}/generate",
                json={
                    "caption": caption,
                    "lyrics": lyrics,
                    "bpm": bpm,
                    "duration": duration,
                    "language": vocal_lang,
                    "batch_size": 1,
                    "key": config.key,
                    "time_signature": key_map.get(config.time_signature, config.time_signature.replace("/", "") if config.time_signature else ""),
                    "inference_steps": config.inference_steps,
                    "guidance_scale": config.guidance_scale,
                    "negative_prompt": config.negative_prompt,
                    "solver": config.solver,
                    "bitrate": config.bitrate,
                    "lora_name": config.lora_name,
                    "lora_strength": config.lora_strength,
                },
                timeout=600,
            )

            if resp.status_code != 200:
                logger.error("ACE-Step runner returned %d for %s: %s", resp.status_code, gen_id, resp.text[:200])
                await _db.update_music_generation_status(gen_id, "failed")
                return

            body = resp.json()
            files = body.get("files", [])

            if not files:
                logger.error("No files in ACE-Step response for %s", gen_id)
                await _db.update_music_generation_status(gen_id, "failed")
                return

            src_path = Path(files[0])
            if not src_path.exists():
                logger.error("Output file not found: %s", src_path)
                await _db.update_music_generation_status(gen_id, "failed")
                return

            output_path = gen_dir / f"{gen_id}.mp3"
            shutil.copy2(str(src_path), output_path)
            await _db.update_music_generation_status(gen_id, "completed", str(output_path))
            await _db.log_activity(
                "generation",
                f"Music generation completed: {config.title or 'Untitled'}",
                description=f"Genre: {config.genre or 'N/A'}, Duration: {config.duration}s",
                service_id="ace-step",
                status="success",
                metadata={"gen_id": gen_id, "genre": config.genre, "output": str(output_path)},
            )

    except Exception as e:
        logger.error("Music generation failed for %s: %s", gen_id, e)
        await _db.update_music_generation_status(gen_id, "failed")


# --- History ---


@router.get("/music/history")
async def list_history(starred: bool | None = Query(None)):
    return await _db.list_music_generations(starred_only=bool(starred))


@router.patch("/music/history/{gen_id}")
async def update_history(gen_id: str, data: MusicHistoryUpdateRequest):
    gen = await _db.get_music_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    await _db.update_music_generation(
        gen_id,
        starred=data.starred,
        tags=data.tags,
    )
    return {"status": "ok"}


@router.delete("/music/history/{gen_id}")
async def delete_history(gen_id: str):
    gen = await _db.get_music_generation(gen_id)
    if not gen:
        raise HTTPException(404, "Generation not found")
    if gen.audio_path:
        p = Path(gen.audio_path)
        if p.exists():
            p.unlink()
    await _db.delete_music_generation(gen_id)
    return {"status": "ok"}


# --- Samples ---

_SAMPLES_DIR = Path(__file__).resolve().parent.parent.parent.parent / "samples"
_samples_lock = asyncio.Lock()


def _samples_manifest_path() -> Path:
    return _SAMPLES_DIR / "manifest.json"


def _load_samples_manifest() -> list[dict]:
    p = _samples_manifest_path()
    if p.exists():
        return json.loads(p.read_text())
    return []


def _save_samples_manifest(samples: list[dict]):
    _SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    _samples_manifest_path().write_text(json.dumps(samples, indent=2))


@router.get("/music/samples")
async def list_samples():
    return _load_samples_manifest()


@router.post("/music/samples")
async def upload_sample(name: str = Form(...), audio: UploadFile = File(...)):
    _SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    import uuid as _uuid
    sample_id = _uuid.uuid4()[:8]
    ext = Path(audio.filename or "audio.mp3").suffix or ".mp3"
    filename = f"{sample_id}{ext}"
    dest = _SAMPLES_DIR / filename
    content = await audio.read()
    temp_dest = dest.with_suffix(dest.suffix + ".tmp")
    try:
        temp_dest.write_bytes(content)
        temp_dest.replace(dest)  # atomic rename
    except Exception:
        temp_dest.unlink(missing_ok=True)
        raise

    from datetime import datetime, timezone
    sample = {
        "id": sample_id,
        "name": name,
        "filename": filename,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    async with _samples_lock:
        manifest = _load_samples_manifest()
        manifest.append(sample)
        _save_samples_manifest(manifest)
    return {"status": "ok", "sample": sample}


@router.get("/music/samples/{sample_id}/audio")
async def get_sample_audio(sample_id: str):
    manifest = _load_samples_manifest()
    sample = next((s for s in manifest if s["id"] == sample_id), None)
    if not sample:
        raise HTTPException(404, "Sample not found")
    path = _SAMPLES_DIR / sample["filename"]
    if not path.exists():
        raise HTTPException(404, "Audio file not found")
    return FileResponse(str(path), media_type="audio/mpeg", filename=sample["filename"], content_disposition_type="inline")


@router.delete("/music/samples/{sample_id}")
async def delete_sample(sample_id: str):
    async with _samples_lock:
        manifest = _load_samples_manifest()
        sample = next((s for s in manifest if s["id"] == sample_id), None)
        if not sample:
            raise HTTPException(404, "Sample not found")
        path = _SAMPLES_DIR / sample["filename"]
        if path.exists():
            path.unlink()
        manifest = [s for s in manifest if s["id"] != sample_id]
        _save_samples_manifest(manifest)
    return {"status": "ok"}


# --- LLM Chat with Tools ---


@router.post("/music/chat")
async def music_chat(request: MusicChatRequest):
    """Stream LLM chat with web search/scrape tools for music assistance."""
    system = SYSTEM_PROMPT.replace("Always respond in English", f"Always respond in {request.language}")

    system_parts = [system]

    # Inject available LoRA style models
    lora_dir = _find_lora_dir()
    if lora_dir:
        available_loras = await list_loras()
        if available_loras:
            lora_info = "\n".join(
                f"- {l.name}: {l.display_name} — {l.description or 'Style model'}"
                f"{' (trigger: ' + l.trigger_words + ')' if l.trigger_words else ''}"
                for l in available_loras
            )
            system_parts.append(f"Available style models (LoRA adapters):\n{lora_info}\n\nYou can recommend these when the user's genre/style matches. Include lora_name and lora_strength in the config JSON when appropriate.")

    if request.selected_config:
        config_context = f"""Current selected config:
{json.dumps(request.selected_config.model_dump(), indent=2)}

The user is editing this config. Modify it based on their request and output an updated <<CONFIG>> block."""
        system_parts.append(config_context)

    messages = [{"role": "system", "content": "\n\n".join(system_parts)}]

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
        llm_base = _get_llm_base()
        async with httpx.AsyncClient(timeout=300) as client:
            # First pass: stream from LLM, collect tool calls, yield content chunks
            req = client.build_request(
                "POST",
                f"{llm_base}/v1/chat/completions",
                json={
                    "model": _MODEL_NAME,
                    "messages": messages,
                    "tools": tools,
                    "stream": True,
                },
                timeout=300,
            )
            resp = await client.send(req, stream=True)

            tool_calls: dict[int, dict] = {}
            collected_content: list[str] = []
            buffer = ""

            async for chunk in resp.aiter_bytes():
                # Parse SSE lines from raw bytes
                text = chunk.decode(errors="replace")
                buffer += text
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.strip()
                    if not line or not line.startswith("data: "):
                        continue
                    payload = line[6:]
                    if payload == "[DONE]":
                        continue
                    try:
                        parsed = json.loads(payload)
                        delta = parsed.get("choices", [{}])[0].get("delta", {})
                        if delta.get("content"):
                            collected_content.append(delta["content"])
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
                    except (json.JSONDecodeError, IndexError):
                        pass

                # If no tool calls so far, yield the raw chunk through to client
                if not tool_calls:
                    yield chunk

            await resp.aclose()

            # If tool calls were made, execute them and get final response
            if tool_calls:
                content_so_far = "".join(collected_content)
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

                # Second pass: stream the follow-up response directly
                resp2 = await client.send(
                    client.build_request(
                        "POST",
                        f"{llm_base}/v1/chat/completions",
                        json={
                            "model": _MODEL_NAME,
                            "messages": messages,
                            "stream": True,
                        },
                        timeout=300,
                    ),
                    stream=True,
                )
                async for chunk in resp2.aiter_bytes():
                    yield chunk
                await resp2.aclose()
            elif not collected_content:
                # No content and no tool calls — yield [DONE]
                yield b"data: [DONE]\n\n"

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


_BLOCKED_NETWORKS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("169.254.0.0/16"),
]


def _resolve_url(url: str) -> tuple[bool, str | None]:
    """Check if a URL targets a private network and return the resolved IP.

    Returns (is_private, resolved_ip). If is_private is True, the URL should be blocked.
    """
    import socket
    try:
        parsed = urlparse(url)
        hostname = parsed.hostname
        if not hostname:
            return True, None
        if hostname.lower() in ("localhost", "localhost.localdomain"):
            return True, None
        resolved = socket.getaddrinfo(hostname, parsed.port or 80, proto=socket.IPPROTO_TCP)
        for family, _type, _proto, _canon, sockaddr in resolved:
            addr = ipaddress.ip_address(sockaddr[0])
            for network in _BLOCKED_NETWORKS:
                if addr in network:
                    return True, None
            return False, str(addr)
    except (socket.gaierror, ValueError, OSError):
        return True, None
    return True, None


def _is_private_url(url: str) -> bool:
    is_private, _ = _resolve_url(url)
    return is_private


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
    is_private, resolved_ip = _resolve_url(url)
    if is_private:
        return "Error: URL targets a private/internal network"
    parsed = urlparse(url)
    # Use the resolved IP directly to prevent DNS rebinding
    safe_url = parsed._replace(netloc=f"{resolved_ip}:{parsed.port or 80}").geturl()
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        try:
            resp = await client.get(
                safe_url,
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; Stack/1.0)",
                    "Host": parsed.hostname,
                },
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
