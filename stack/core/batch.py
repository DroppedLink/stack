"""Background batch TTS generation processor."""

import asyncio
import io
import json
import zipfile
from pathlib import Path

import httpx

from stack.core.audio_utils import save_wav, load_audio

_jobs: dict[str, dict] = {}


def create_job(job_id: str, texts: list[str], preset_id: str | None, params: dict):
    _jobs[job_id] = {
        "id": job_id,
        "status": "pending",
        "total": len(texts),
        "completed": 0,
        "texts": texts,
        "preset_id": preset_id,
        "params": params,
        "results": [],
        "error": None,
    }


def get_job(job_id: str) -> dict | None:
    return _jobs.get(job_id)


async def run_job(job_id: str, tts_endpoint: str, voices_dir: Path):
    """Execute a batch job in the background."""
    job = _jobs.get(job_id)
    if not job:
        return

    job["status"] = "running"

    # Resolve preset audio if needed
    ref_text = ""
    ref_audio_bytes = None
    ref_audio_filename = "ref.wav"

    if job["preset_id"]:
        manifest_path = voices_dir / "manifest.json"
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text())
            preset = next((p for p in manifest.get("presets", []) if p["id"] == job["preset_id"]), None)
            if preset:
                ref_text = preset.get("ref_text", "")
                audio_path = voices_dir / preset["file"]
                if audio_path.exists():
                    ref_audio_bytes = audio_path.read_bytes()
                    ref_audio_filename = preset["file"]

    params = job["params"]

    async with httpx.AsyncClient(timeout=120) as client:
        for i, text in enumerate(job["texts"]):
            try:
                data = {
                    "text": text,
                    "ref_text": ref_text,
                    "speed": str(params.get("speed", 1.0)),
                    "cfg_strength": str(params.get("cfg_strength", 2.0)),
                    "nfe_step": str(params.get("nfe_step", 32)),
                    "sway_sampling_coef": str(params.get("sway_sampling_coef", -1.0)),
                    "remove_silence": str(params.get("remove_silence", False)).lower(),
                    "seed": str(params.get("seed", "")),
                    "cross_fade_duration": str(params.get("cross_fade_duration", 0.15)),
                }
                files = {}
                if ref_audio_bytes:
                    files["ref_audio"] = (ref_audio_filename, ref_audio_bytes, "audio/wav")

                resp = await client.post(
                    f"{tts_endpoint}/v1/audio/speech/upload",
                    data=data,
                    files=files if files else None,
                )

                if resp.status_code == 200:
                    job["results"].append({
                        "index": i,
                        "text": text,
                        "audio": resp.content,
                        "status": "ok",
                    })
                else:
                    job["results"].append({
                        "index": i,
                        "text": text,
                        "audio": None,
                        "status": "error",
                        "error": resp.text[:200],
                    })
            except Exception as e:
                job["results"].append({
                    "index": i,
                    "text": text,
                    "audio": None,
                    "status": "error",
                    "error": str(e),
                })

            job["completed"] = i + 1

    job["status"] = "completed"


def job_to_zip(job_id: str) -> bytes:
    """Package completed job results into a ZIP file."""
    job = _jobs.get(job_id)
    if not job:
        return b""

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for result in job["results"]:
            if result["audio"]:
                idx = result["index"] + 1
                filename = f"{idx:03d}.wav"
                zf.writestr(filename, result["audio"])

    return buf.getvalue()


def cleanup_job(job_id: str):
    _jobs.pop(job_id, None)
