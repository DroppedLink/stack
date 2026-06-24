"""Shared ACE-Step music generation core.

Extracts the caption builder and the generation core that were duplicated
between the internal music router (``stack/server/api/music.py``) and the
external music API (``stack/server/api/music_api.py``). Both now call
``run_acestep_generation`` so the ACE-Step request payload, post-processing,
caching, and status transitions live in one place.

This is a pure dedup refactor: behavior (status transitions, the ``/generate``
payload, post-processing order, caching, and activity logging) is preserved
exactly.
"""

import logging
import shutil
import time
from pathlib import Path

import httpx

from stack.core.audio_processor import normalize_volume, apply_fade
from stack.core.lyrics_normalizer import normalize_lyrics
from stack.core.music_cache import music_cache
from stack.models import MusicConfig

logger = logging.getLogger("stack.music_generation")

# Language and time-signature maps, kept local to this module.
_LANG_MAP = {
    "English": "en", "Spanish": "es", "French": "fr", "German": "de",
    "Japanese": "ja", "Korean": "ko", "Chinese": "zh", "Portuguese": "pt",
    "Italian": "it", "Russian": "ru", "Arabic": "ar", "Hindi": "hi",
    "Turkish": "tr", "Thai": "th", "Vietnamese": "vi", "Indonesian": "id",
    "Dutch": "nl", "Polish": "pl", "Swedish": "sv", "Czech": "cs",
}

_KEY_MAP = {"4/4": "4", "3/4": "3", "6/8": "6", "2/4": "2"}


def build_acestep_caption(config: MusicConfig) -> str:
    """Build caption for ACE-Step from config."""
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


async def run_acestep_generation(
    db,
    gen_id: str,
    config: MusicConfig,
    gen_dir: Path,
    acestep_base: str,
    *,
    queued_at: float | None = None,
) -> str | None:
    """Run ACE-Step generation via the runner's ``/generate`` endpoint.

    Shared core used by both the internal music router and the external music
    API. Updates DB status, POSTs to ``{acestep_base}/generate``, copies the
    produced file into ``gen_dir/{gen_id}.mp3``, applies volume normalization
    and optional fades, marks the generation completed, caches seeded results,
    and logs a success activity row.

    When ``queued_at`` is provided (internal path), queue-latency metrics are
    included in the success log; otherwise the queue metric is omitted (external
    path). On any failure (non-200 response, no files, missing source file, or
    any exception) the generation is marked ``failed`` and ``None`` is returned.

    Args:
        db: Database handle.
        gen_id: Generation ID.
        config: Music configuration.
        gen_dir: Output directory.
        acestep_base: ACE-Step runner base URL.
        queued_at: Optional ``time.monotonic()`` timestamp from when the request
            was queued, enabling queue/generation latency metrics.

    Returns:
        The output path as a string on success, else ``None``.
    """
    generation_start = time.monotonic()
    queue_latency = (generation_start - queued_at) if queued_at is not None else 0
    try:
        await db.update_music_generation_status(gen_id, "generating")

        caption = build_acestep_caption(config)
        bpm = int(config.tempo) if config.tempo.isdigit() else 120
        duration = max(10, min(config.duration, 600)) if config.duration else 180

        vocal_lang = _LANG_MAP.get(config.language, "unknown")

        # Normalize lyrics
        if config.instrumental:
            lyrics = "[Instrumental]"
        else:
            lyrics = config.lyrics or ""
            if lyrics:
                try:
                    lyrics = normalize_lyrics(lyrics)
                    logger.debug("Lyrics normalized for generation %s", gen_id)
                except Exception as e:
                    logger.warning("Lyrics normalization failed: %s", e)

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
                    "time_signature": _KEY_MAP.get(config.time_signature, config.time_signature.replace("/", "") if config.time_signature else ""),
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
                await db.update_music_generation_status(gen_id, "failed")
                return None

            body = resp.json()
            files = body.get("files", [])

            if not files:
                logger.error("No files in ACE-Step response for %s", gen_id)
                await db.update_music_generation_status(gen_id, "failed")
                return None

            src_path = Path(files[0])
            if not src_path.exists():
                logger.error("Output file not found: %s", src_path)
                await db.update_music_generation_status(gen_id, "failed")
                return None

            output_path = gen_dir / f"{gen_id}.mp3"
            shutil.copy2(str(src_path), output_path)

            # Post-processing: normalize volume
            try:
                normalized_path = await normalize_volume(str(output_path))
                if Path(normalized_path).exists():
                    shutil.move(normalized_path, str(output_path))
                    logger.info("Applied volume normalization to %s", gen_id)
            except Exception as e:
                logger.warning("Volume normalization failed for %s: %s", gen_id, e)

            # Post-processing: fade in/out (if specified in config)
            fade_in = getattr(config, 'fade_in', 0.0)
            fade_out = getattr(config, 'fade_out', 0.0)
            if fade_in > 0 or fade_out > 0:
                try:
                    faded_path = await apply_fade(str(output_path), fade_in, fade_out)
                    if Path(faded_path).exists() and str(faded_path) != str(output_path):
                        shutil.move(str(faded_path), str(output_path))
                        logger.info("Applied fade in/out to %s", gen_id)
                except Exception as e:
                    logger.warning("Fade processing failed for %s: %s", gen_id, e)

            generation_complete = time.monotonic()
            generation_latency = generation_complete - generation_start
            total_latency = queue_latency + generation_latency

            await db.update_music_generation_status(gen_id, "completed", str(output_path))

            # Build success-log metadata; include the queue metric only when a
            # queued_at timestamp was supplied (internal path).
            metadata = {
                "gen_id": gen_id,
                "genre": config.genre,
                "output": str(output_path),
                "generation_latency_seconds": round(generation_latency, 2),
                "total_latency_seconds": round(total_latency, 2),
            }
            if queued_at is not None:
                metadata["queue_latency_seconds"] = round(queue_latency, 2)

            await db.log_activity(
                "generation",
                f"Music generation completed: {config.title or 'Untitled'}",
                description=f"Genre: {config.genre or 'N/A'}, Duration: {config.duration}s, Time: {total_latency:.1f}s",
                service_id="ace-step",
                status="success",
                metadata=metadata,
            )

            # Cache the result if deterministic (seeded)
            seed = getattr(config, 'seed', None)
            if seed is not None:
                try:
                    music_cache.put(
                        caption=config.caption or "",
                        lyrics=config.lyrics or "",
                        bpm=bpm,
                        duration=duration,
                        key=config.key or "",
                        time_signature=config.time_signature or "",
                        seed=seed,
                        generation_id=gen_id,
                        audio_path=str(output_path),
                        lora_name=config.lora_name or None,
                        lora_strength=config.lora_strength,
                    )
                    logger.info("Cached generation %s with seed=%s", gen_id, seed)
                except Exception as e:
                    logger.warning("Failed to cache generation %s: %s", gen_id, e)

            logger.info(
                "Generation %s completed: queue=%.1fs, generation=%.1fs, total=%.1fs",
                gen_id, queue_latency, generation_latency, total_latency,
            )

            return str(output_path)

    except Exception as e:
        logger.error("Music generation failed for %s: %s", gen_id, e)
        await db.update_music_generation_status(gen_id, "failed")
        return None
