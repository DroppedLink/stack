"""Shared media-serving helpers for audio/image responses.

Extracted from the duplicated format-conversion and file-serving logic in the
music, image, and voice routers so they share a single implementation. These
helpers preserve the exact status codes, response shapes, and headers of the
original inline router code (a pure dedup refactor).
"""

import io
import subprocess
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse, Response
from PIL import Image

from stack.core.audio_processor import convert_format, generate_waveform_png


async def convert_or_serve_audio(
    path: Path,
    output_format: str,
    *,
    fallback_on_error: bool = False,
) -> Response:
    """Serve audio at ``path`` in ``output_format``, converting if needed.

    - 422 if ``output_format`` is not one of wav/mp3/ogg/flac.
    - If mp3 is requested and ``path`` is already ``.mp3``, serve directly with
      Range support (FileResponse, inline).
    - Otherwise convert via ``convert_format`` and return the bytes inline. On
      conversion error, fall back to the original file when
      ``fallback_on_error`` is set, else raise 500.
    """
    format_map = {
        "wav": "audio/wav",
        "mp3": "audio/mpeg",
        "ogg": "audio/ogg",
        "flac": "audio/flac",
    }

    if output_format not in format_map:
        raise HTTPException(422, f"Unsupported format '{output_format}'. Use: wav, mp3, ogg, flac")

    # If requested format matches source (MP3), serve directly with Range support
    if output_format == "mp3" and path.suffix == ".mp3":
        return FileResponse(
            str(path),
            media_type="audio/mpeg",
            filename=path.name,
            content_disposition_type="inline",
        )

    # Convert to requested format
    try:
        audio_bytes = await convert_format(path, output_format)
        return Response(
            content=audio_bytes,
            media_type=format_map[output_format],
            headers={
                "Content-Disposition": f"inline; filename=\"{path.stem}.{output_format}\"",
                "X-Output-Format": output_format,
            },
        )
    except Exception as e:
        if fallback_on_error:
            return FileResponse(
                str(path),
                media_type="audio/mpeg",
                filename=path.name,
                content_disposition_type="inline",
            )
        raise HTTPException(500, f"Audio conversion failed: {e}")


async def serve_waveform(audio_path: Path, waveform_dir: Path, gen_id: str) -> Response:
    """Serve (and cache) a PNG waveform for ``audio_path``.

    Returns the cached PNG via FileResponse if it already exists, otherwise
    generates it, writes it to ``waveform_dir/{gen_id}.png``, and returns the
    fresh bytes with an ``X-Waveform-Generated`` header. On generation failure
    raises 500.
    """
    waveform_dir.mkdir(parents=True, exist_ok=True)
    wf = waveform_dir / f"{gen_id}.png"

    # Check if waveform already exists
    if wf.exists():
        return FileResponse(
            str(wf),
            media_type="image/png",
            filename=wf.name,
        )

    # Generate waveform on first request
    try:
        wb = await generate_waveform_png(audio_path)
        wf.write_bytes(wb)
        return Response(
            content=wb,
            media_type="image/png",
            headers={"X-Waveform-Generated": "true"},
        )
    except Exception as e:
        raise HTTPException(500, f"Waveform generation failed: {e}")


def serve_image_with_format(
    path: Path,
    fmt: str,
    *,
    fallback_on_error: bool = False,
) -> Response:
    """Serve image at ``path``, optionally converting to ``fmt``.

    - If ``fmt`` is empty or unsupported, serve the original file inline with a
      media type inferred from its extension (default image/png).
    - If the requested format already matches the source extension (or jpg vs
      jpeg), serve the original inline.
    - Otherwise convert with Pillow (forcing RGB for JPEG when needed) and
      return the bytes inline. On conversion error, fall back to the original
      when ``fallback_on_error`` is set, else raise 500.
    """
    format_map = {
        "png": "image/png",
        "jpeg": "image/jpeg",
        "jpg": "image/jpeg",
        "webp": "image/webp",
    }

    # If no format conversion requested, serve the original file
    if not fmt or fmt.lower() not in format_map:
        # Determine media type from file extension
        ext = path.suffix.lower().lstrip(".")
        media_type = format_map.get(ext, "image/png")
        return FileResponse(
            str(path),
            media_type=media_type,
            filename=path.name,
            content_disposition_type="inline",
        )

    output_format = fmt.lower()

    # If requested format matches source, serve directly
    source_ext = path.suffix.lower().lstrip(".")
    if output_format == source_ext or (output_format == "jpg" and source_ext == "jpeg"):
        media_type = format_map.get(source_ext, "image/png")
        return FileResponse(
            str(path),
            media_type=media_type,
            filename=path.name,
            content_disposition_type="inline",
        )

    # Convert to requested format using Pillow
    try:
        img = Image.open(str(path))
        buf = io.BytesIO()
        # Ensure RGB mode for JPEG (no alpha channel support)
        if output_format in ("jpeg", "jpg") and img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.save(buf, format=output_format.upper() if output_format != "jpg" else "JPEG")
        return Response(
            content=buf.getvalue(),
            media_type=format_map[output_format],
            headers={
                "Content-Disposition": f"inline; filename=\"{path.stem}.{output_format}\"",
                "X-Output-Format": output_format,
            },
        )
    except Exception as e:
        if fallback_on_error:
            return FileResponse(
                str(path),
                media_type="image/png",
                filename=path.name,
                content_disposition_type="inline",
            )
        raise HTTPException(500, f"Image conversion failed: {e}")


def convert_audio_format(
    audio_bytes: bytes,
    content_type: str,
    output_format: str,
    *,
    logger=None,
) -> tuple[bytes, str]:
    """Convert in-memory WAV bytes to mp3/ogg via an ffmpeg pipe.

    - 422 if ``output_format`` is not one of wav/mp3/ogg.
    - For wav, returns the input unchanged.
    - For mp3/ogg, pipes through ffmpeg with a valid ``-q:a 4`` for both codecs
      (the original code passed an empty string for ogg). On ffmpeg failure,
      timeout, or a missing binary, warns (if ``logger`` given) and falls back
      to the original WAV bytes.

    Returns ``(bytes, content_type)``.
    """
    format_map = {"wav": "audio/wav", "mp3": "audio/mpeg", "ogg": "audio/ogg"}
    if output_format not in format_map:
        raise HTTPException(422, f"Unsupported format '{output_format}'. Use: wav, mp3, ogg")

    if output_format == "wav":
        return (audio_bytes, content_type)

    codec = "libmp3lame" if output_format == "mp3" else "libvorbis"
    cmd = [
        "ffmpeg", "-y", "-i", "pipe:0",
        "-f", output_format,
        "-codec:a", codec,
        "-q:a", "4",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(
            cmd,
            input=audio_bytes,
            capture_output=True,
            timeout=15,
        )
        if proc.returncode != 0:
            if logger:
                logger.warning("ffmpeg conversion failed: %s", proc.stderr.decode()[:200])
            return (audio_bytes, content_type)
        return (proc.stdout, format_map[output_format])
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        if logger:
            logger.warning("Audio conversion failed, returning WAV: %s", exc)
        return (audio_bytes, content_type)
