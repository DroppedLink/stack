import json
import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse

from stack.core.paths import safe_join

# Max upload size for preset reference audio. Defined locally (mirrors
# voice.MAX_AUDIO_SIZE) because voice.py imports helpers from this module, so
# importing back from voice.py would be a circular import.
MAX_AUDIO_SIZE = 50 * 1024 * 1024

router = APIRouter()

_logger = logging.getLogger("stack.voice")


# --- Shared helpers (owned by presets module) ---


def _voices_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent.parent / "voices"


def _load_manifest() -> dict:
    manifest_path = _voices_dir() / "manifest.json"
    if manifest_path.exists():
        return json.loads(manifest_path.read_text())
    return {"presets": []}


def _save_manifest(manifest: dict):
    manifest_path = _voices_dir() / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))


def _load_preset_audio(preset_id: str) -> tuple[bytes, str, str] | None:
    """Load preset audio bytes, filename, and ref_text.

    Returns (audio_bytes, filename, ref_text) or None if preset not found
    or audio file missing.
    """
    manifest = _load_manifest()
    preset = next((p for p in manifest.get("presets", []) if p["id"] == preset_id), None)
    if not preset:
        return None
    try:
        audio_path = safe_join(_voices_dir(), preset["file"])
    except ValueError:
        return None
    if not audio_path.exists():
        return None
    return (audio_path.read_bytes(), audio_path.name, preset.get("ref_text", ""))


def _ambient_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent.parent / "assets" / "ambient"


# --- Voice Presets ---


@router.get("/voice/presets")
async def list_voice_presets(q: str = "", emotion: str = "", tag: str = "", limit: int = 50, offset: int = 0):
    manifest = _load_manifest()
    presets = manifest["presets"]
    if q:
        ql = q.lower()
        presets = [p for p in presets if ql in p.get("name", "").lower() or ql in p.get("description", "").lower()]
    if emotion:
        presets = [p for p in presets if emotion.lower() in [e.lower() for e in p.get("emotions", [])]]
    if tag:
        presets = [p for p in presets if tag.lower() in [t.lower() for t in p.get("tags", [])]]
    return presets[offset:offset + limit]


@router.get("/voice/presets/{preset_id}/audio")
async def get_preset_audio(preset_id: str):
    manifest = _load_manifest()
    preset = next((p for p in manifest["presets"] if p["id"] == preset_id), None)
    if not preset:
        raise HTTPException(404, f"Preset '{preset_id}' not found")
    try:
        path = safe_join(_voices_dir(), preset["file"])
    except ValueError:
        raise HTTPException(400, "Invalid preset audio path")
    if not path.exists():
        raise HTTPException(404, f"Preset audio file not found")
    return FileResponse(path, media_type="audio/wav", filename=path.name, content_disposition_type="inline")


@router.post("/voice/presets")
async def create_voice_preset(
    name: str = Form(...),
    description: str = Form(default=""),
    gender: str = Form(default="unknown"),
    accent: str = Form(default=""),
    ref_text: str = Form(default=""),
    audio: UploadFile = File(...),
):
    voices_dir = _voices_dir()
    voices_dir.mkdir(exist_ok=True)

    preset_id = name.lower().replace(" ", "_").replace("-", "_")
    manifest = _load_manifest()
    existing_ids = {p["id"] for p in manifest["presets"]}
    base_id = preset_id
    counter = 1
    while preset_id in existing_ids:
        preset_id = f"{base_id}_{counter}"
        counter += 1

    filename = f"preset_{preset_id}.wav"
    content = await audio.read(MAX_AUDIO_SIZE + 1)
    if len(content) > MAX_AUDIO_SIZE:
        raise HTTPException(413, f"Audio file exceeds {MAX_AUDIO_SIZE // (1024 * 1024)}MB limit")
    # preset_id derives from the user-supplied name; contain the write target.
    try:
        dest = safe_join(voices_dir, filename)
    except ValueError:
        raise HTTPException(400, "Invalid preset name")
    dest.write_bytes(content)

    preset = {
        "id": preset_id,
        "name": name,
        "description": description,
        "gender": gender,
        "accent": accent,
        "ref_text": ref_text,
        "file": filename,
    }
    manifest["presets"].append(preset)
    _save_manifest(manifest)

    return {"status": "created", "preset": preset}


@router.delete("/voice/presets/{preset_id}")
async def delete_voice_preset(preset_id: str):
    manifest = _load_manifest()
    preset = next((p for p in manifest["presets"] if p["id"] == preset_id), None)
    if not preset:
        raise HTTPException(404, f"Preset '{preset_id}' not found")

    try:
        path = safe_join(_voices_dir(), preset["file"])
    except ValueError:
        raise HTTPException(400, "Invalid preset audio path")
    if path.exists():
        path.unlink()

    manifest["presets"] = [p for p in manifest["presets"] if p["id"] != preset_id]
    _save_manifest(manifest)
    return {"status": "deleted", "preset_id": preset_id}


@router.patch("/voice/presets/{preset_id}")
async def update_voice_preset(
    preset_id: str,
    name: str | None = Form(default=None),
    description: str | None = Form(default=None),
    gender: str | None = Form(default=None),
    accent: str | None = Form(default=None),
    ref_text: str | None = Form(default=None),
    audio: UploadFile | None = File(default=None),
):
    manifest = _load_manifest()
    preset = next((p for p in manifest["presets"] if p["id"] == preset_id), None)
    if not preset:
        raise HTTPException(404, f"Preset '{preset_id}' not found")

    if name is not None:
        preset["name"] = name
    if description is not None:
        preset["description"] = description
    if gender is not None:
        preset["gender"] = gender
    if accent is not None:
        preset["accent"] = accent
    if ref_text is not None:
        preset["ref_text"] = ref_text

    if audio:
        voices_dir = _voices_dir()
        content = await audio.read(MAX_AUDIO_SIZE + 1)
        if len(content) > MAX_AUDIO_SIZE:
            raise HTTPException(413, f"Audio file exceeds {MAX_AUDIO_SIZE // (1024 * 1024)}MB limit")
        try:
            dest = safe_join(voices_dir, preset["file"])
        except ValueError:
            raise HTTPException(400, "Invalid preset audio path")
        dest.write_bytes(content)

    _save_manifest(manifest)
    return {"status": "updated", "preset": preset}
