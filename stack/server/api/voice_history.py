import json
import logging
import uuid
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from stack.config import StackConfig
from stack.core.arbiter import Arbiter
from stack.core.autostart import ensure_service_running
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.server.api.services import _get_service_endpoint
from stack.server.dependencies import get_arbiter, get_config, get_db, get_supervisor

router = APIRouter()

_logger = logging.getLogger("stack.voice")


def init_voice_history(*args, **kwargs):  # back-compat no-op; deps come via Depends()
    pass


# --- Generation History ---


@router.get("/voice/history")
async def list_history(
    starred: bool = False, limit: int = 50, offset: int = 0,
    db: Database = Depends(get_db),
):
    return await db.list_generations(starred_only=starred, limit=limit, offset=offset)


@router.get("/voice/history/{gen_id}/audio")
async def get_history_audio(gen_id: str, db: Database = Depends(get_db)):
    record = await db.get_generation(gen_id)
    if not record:
        raise HTTPException(404, f"Generation '{gen_id}' not found")
    if not record.audio_path or not Path(record.audio_path).exists():
        raise HTTPException(404, "Audio file not found")
    return FileResponse(record.audio_path, media_type="audio/wav", filename=f"{gen_id}.wav", content_disposition_type="inline")


@router.patch("/voice/history/{gen_id}")
async def update_history(
    gen_id: str, starred: bool | None = None, tags: str | None = None,
    db: Database = Depends(get_db),
):
    record = await db.get_generation(gen_id)
    if not record:
        raise HTTPException(404, f"Generation '{gen_id}' not found")
    await db.update_generation(
        gen_id,
        starred=starred,
        tags=json.loads(tags) if tags else None,
    )
    return {"status": "updated", "gen_id": gen_id}


@router.delete("/voice/history/{gen_id}")
async def delete_history(gen_id: str, db: Database = Depends(get_db)):
    record = await db.get_generation(gen_id)
    if not record:
        raise HTTPException(404, f"Generation '{gen_id}' not found")
    if record.audio_path and Path(record.audio_path).exists():
        Path(record.audio_path).unlink()
    await db.delete_generation(gen_id)
    return {"status": "deleted", "gen_id": gen_id}


@router.post("/voice/history/{gen_id}/regenerate")
async def regenerate_from_history(
    gen_id: str,
    db: Database = Depends(get_db),
    supervisor: Supervisor = Depends(get_supervisor),
    config: StackConfig = Depends(get_config),
    arbiter: Arbiter = Depends(get_arbiter),
):
    record = await db.get_generation(gen_id)
    if not record:
        raise HTTPException(404, f"Generation '{gen_id}' not found")

    endpoint = _get_service_endpoint("f5-tts")
    if not endpoint:
        # Auto-start F5-TTS if needed
        success, _was_running, err = await ensure_service_running(
            "f5-tts", supervisor, db, config, arbiter,
        )
        if not success:
            raise HTTPException(503, err)
        endpoint = _get_service_endpoint("f5-tts")
        if not endpoint:
            raise HTTPException(503, "F5-TTS service failed to start")

    text = await db.apply_pronunciations(record.text)
    params = record.params

    async with httpx.AsyncClient(timeout=120) as client:
        data = {
            "text": text, "ref_text": record.ref_text,
            "speed": str(params.get("speed", 1.0)),
            "cfg_strength": str(params.get("cfg_strength", 2.0)),
            "nfe_step": str(params.get("nfe_step", 32)),
            "sway_sampling_coef": str(params.get("sway_sampling_coef", -1.0)),
            "remove_silence": str(params.get("remove_silence", False)).lower(),
            "seed": str(params.get("seed", "")),
        }
        resp = await client.post(
            f"{endpoint}/v1/audio/speech/upload",
            data=data,
        )

    content_type = resp.headers.get("content-type", "audio/wav")
    audio_bytes = resp.content
    new_id = str(uuid.uuid4())[:8]
    gens_dir = Path(__file__).resolve().parent.parent.parent.parent / "generations"
    gens_dir.mkdir(exist_ok=True)
    (gens_dir / f"{new_id}.wav").write_bytes(audio_bytes)

    new_record = await db.save_generation(
        text=text,
        audio_path=str(gens_dir / f"{new_id}.wav"),
        preset_id=record.preset_id,
        ref_text=record.ref_text,
        params=params,
        tags=record.tags,
    )
    return {"status": "regenerated", "generation": new_record.model_dump()}
