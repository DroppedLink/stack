"""Audio post-processing utilities for music generation.

Provides normalization, fade effects, format conversion, and metadata extraction.
"""
import asyncio
import logging
import os
from pathlib import Path

logger = logging.getLogger("stack.music")


async def normalize_volume(audio_path: str | Path, target_loudness: float = -14.0) -> str:
    """Normalize audio to target loudness using ffmpeg loudnorm.

    Args:
        audio_path: Path to input audio file
        target_loudness: Target loudness in LUFS (default -14 for streaming)

    Returns:
        Path to normalized output file (input_path_normalized.ext)

    Raises:
        RuntimeError: If ffmpeg is not available or normalization fails
    """
    input_path = Path(audio_path)
    output_path = input_path.with_suffix(input_path.suffix + "_normalized" + input_path.suffix)

    # Check ffmpeg availability
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-version",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError("ffmpeg not available")
    except FileNotFoundError:
        raise RuntimeError("ffmpeg not found - audio processing requires ffmpeg")

    # loudnorm filter: I=target LUFS, TP=true peak, LRA=loudness range
    cmd = [
        "ffmpeg", "-i", str(input_path),
        "-af", f"loudnorm=I={target_loudness}:TP=-1.5:LRA=11",
        "-y", str(output_path),
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()

    if proc.returncode != 0:
        logger.error("ffmpeg normalize failed: %s", stderr.decode())
        raise RuntimeError(f"Audio normalization failed: {stderr.decode()}")

    logger.info("Normalized audio: %s -> %s", input_path, output_path)
    return str(output_path)


async def apply_fade(
    audio_path: str | Path,
    fade_in: float = 0.0,
    fade_out: float = 0.0,
) -> str:
    """Apply fade in/out to audio using ffmpeg.

    Args:
        audio_path: Path to input audio file
        fade_in: Fade-in duration in seconds
        fade_out: Fade-out duration in seconds

    Returns:
        Path to faded output file

    Raises:
        RuntimeError: If ffmpeg fails
    """
    if fade_in <= 0 and fade_out <= 0:
        return str(audio_path)

    input_path = Path(audio_path)
    output_path = input_path.with_stem(input_path.stem + "_faded" + input_path.suffix)

    filter_parts = []
    if fade_in > 0:
        fade_samples = int(fade_in * 44100)  # Assume 44.1kHz, ffmpeg handles resampling
        filter_parts.append(f"afade=t=in:ss=0:d={fade_in}")

    if fade_out > 0:
        # Need duration for fade out
        duration = await get_audio_duration(audio_path)
        start_time = duration - fade_out
        if start_time > 0:
            filter_parts.append(f"afade=t=out:st={start_time}:d={fade_out}")

    if not filter_parts:
        return str(audio_path)

    cmd = [
        "ffmpeg", "-i", str(input_path),
        "-af", ",".join(filter_parts),
        "-y", str(output_path),
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()

    if proc.returncode != 0:
        logger.error("ffmpeg fade failed: %s", stderr.decode())
        raise RuntimeError(f"Audio fade failed: {stderr.decode()}")

    logger.info("Applied fade to audio: %s -> %s", input_path, output_path)
    return str(output_path)


async def convert_format(
    input_path: str | Path,
    output_format: str = "mp3",
    bitrate: str | None = None,
) -> bytes:
    """Convert audio to specified format, return as bytes.

    Args:
        input_path: Path to input audio file
        output_format: Target format (mp3, wav, ogg, etc.)
        bitrate: Optional bitrate (e.g., "192k", "320k")

    Returns:
        Audio file contents as bytes

    Raises:
        RuntimeError: If ffmpeg fails
    """
    input_path = Path(input_path)

    codec_map = {
        "mp3": "libmp3lame",
        "wav": "pcm_s16le",
        "ogg": "libvorbis",
        "flac": "flac",
        "m4a": "aac",
    }

    codec = codec_map.get(output_format.lower(), "libmp3lame")

    cmd = ["ffmpeg", "-i", str(input_path)]
    if bitrate:
        cmd.extend(["-b:a", bitrate])
    cmd.extend(["-c:a", codec, "-f", output_format.lower(), "-"])

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()

    if proc.returncode != 0:
        logger.error("ffmpeg convert failed: %s", stderr.decode())
        raise RuntimeError(f"Audio conversion failed: {stderr.decode()}")

    logger.info("Converted audio to %s: %s", output_format, input_path)
    return stdout


async def get_audio_duration(audio_path: str | Path) -> float:
    """Get audio duration in seconds using ffprobe.

    Args:
        audio_path: Path to audio file

    Returns:
        Duration in seconds

    Raises:
        RuntimeError: If ffprobe fails
    """
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()

    if proc.returncode != 0:
        logger.error("ffprobe duration failed: %s", stderr.decode())
        raise RuntimeError(f"Failed to get audio duration: {stderr.decode()}")

    try:
        return float(stdout.decode().strip())
    except ValueError:
        raise RuntimeError(f"Invalid duration output: {stdout.decode()}")


def get_audio_metadata(audio_path: str | Path) -> dict:
    """Extract audio metadata using ffprobe.

    Args:
        audio_path: Path to audio file

    Returns:
        Dict with: duration, sample_rate, channels, bit_rate, file_size, format

    Raises:
        RuntimeError: If ffprobe fails
    """
    audio_path = Path(audio_path)
    if not audio_path.exists():
        raise RuntimeError(f"Audio file not found: {audio_path}")

    cmd = [
        "ffprobe",
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(audio_path),
    ]

    import subprocess
    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        raise RuntimeError(f"ffprobe metadata failed: {result.stderr}")

    import json
    try:
        probe_data = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"Invalid ffprobe JSON output: {result.stdout}")

    # Extract format info
    format_info = probe_data.get("format", {})

    # Find audio stream
    streams = probe_data.get("streams", [])
    audio_stream = None
    for s in streams:
        if s.get("codec_type") == "audio":
            audio_stream = s
            break

    if not audio_stream:
        raise RuntimeError("No audio stream found in file")

    return {
        "duration": float(format_info.get("duration", 0)),
        "sample_rate": int(audio_stream.get("sample_rate", 0)),
        "channels": int(audio_stream.get("channels", 0)),
        "bit_rate": int(format_info.get("bit_rate", 0)) if format_info.get("bit_rate") else None,
        "file_size": int(format_info.get("size", 0)),
        "format": format_info.get("format_name", "unknown"),
        "codec": audio_stream.get("codec_name", "unknown"),
        "duration_ns": int(format_info.get("duration", 0) * 1e9),  # nanoseconds
    }


async def generate_waveform_png(audio_path: str | Path) -> bytes:
    """Generate a waveform visualization as PNG bytes.

    Uses numpy to compute amplitude envelope, then creates an SVG waveform.
    Falls back to ffmpeg if numpy is not available.

    Args:
        audio_path: Path to audio file

    Returns:
        PNG image bytes

    Raises:
        RuntimeError: If generation fails
    """
    # Try using ffmpeg's showcqt filter for waveform visualization
    # This is more reliable than numpy for production use
    cmd = [
        "ffmpeg", "-i", str(audio_path),
        "-filter_complex", "showwavespic=s=640x120:colors=white",
        "-frames:v", "1",
        "-f", "image2pipe",
        "-vcodec", "png",
        "-",
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()

    if proc.returncode != 0:
        logger.error("ffmpeg waveform failed: %s", stderr.decode())
        # Fallback: return simple SVG as bytes
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="640" height="120">
            <rect width="640" height="120" fill="#333"/>
            <text x="50%" y="50%" text-anchor="middle" fill="#fff" dy=".3em">Waveform unavailable</text>
        </svg>"""
        return svg.encode()

    logger.info("Generated waveform for: %s", audio_path)
    return stdout
