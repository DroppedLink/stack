import io

import numpy as np
import soundfile as sf


def load_audio(path_or_bytes: str | bytes, target_sr: int | None = None) -> tuple[np.ndarray, int]:
    """Load audio from file path or bytes. Returns (samples, sample_rate)."""
    if isinstance(path_or_bytes, bytes):
        audio, sr = sf.read(io.BytesIO(path_or_bytes))
    else:
        audio, sr = sf.read(path_or_bytes)
    # Convert to mono if stereo
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if target_sr and target_sr != sr:
        audio = _resample(audio, sr, target_sr)
        sr = target_sr
    return audio.astype(np.float32), sr


def save_wav(audio: np.ndarray, sample_rate: int) -> bytes:
    """Encode float32 mono audio to WAV bytes."""
    buf = io.BytesIO()
    sf.write(buf, audio, sample_rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def concat_audio(segments: list[tuple[np.ndarray, int]], crossfade_samples: int = 0) -> tuple[np.ndarray, int]:
    """Concatenate audio segments with optional crossfade. All segments must share sample rate.
    Returns (combined_audio, sample_rate)."""
    if not segments:
        return np.array([], dtype=np.float32), 44100

    sr = segments[0][1]
    audios = [seg[0] for seg in segments]

    if crossfade_samples <= 0:
        return np.concatenate(audios), sr

    result = audios[0]
    for audio in audios[1:]:
        fade_out = np.linspace(1, 0, crossfade_samples)
        fade_in = np.linspace(0, 1, crossfade_samples)
        tail = result[-crossfade_samples:]
        head = audio[:crossfade_samples]
        blended = tail * fade_out + head * fade_in
        result = np.concatenate([
            result[:-crossfade_samples],
            blended,
            audio[crossfade_samples:],
        ])
    return result, sr


def generate_silence(duration_seconds: float, sample_rate: int) -> np.ndarray:
    """Generate silence as float32 array."""
    return np.zeros(int(duration_seconds * sample_rate), dtype=np.float32)


def crossfade(audio_a: np.ndarray, audio_b: np.ndarray, crossfade_samples: int) -> np.ndarray:
    """Crossfade between two audio arrays."""
    fade_out = np.linspace(1, 0, crossfade_samples)
    fade_in = np.linspace(0, 1, crossfade_samples)
    blended = audio_a[-crossfade_samples:] * fade_out + audio_b[:crossfade_samples] * fade_in
    return np.concatenate([
        audio_a[:-crossfade_samples],
        blended,
        audio_b[crossfade_samples:],
    ])


def mix_audio(voice: np.ndarray, background: np.ndarray, voice_vol: float = 1.0,
              bg_vol: float = 0.3, ducking: bool = False, duck_level: float = 0.1,
              duck_window: int = 4800) -> np.ndarray:
    """Mix voice over background audio with optional ducking.
    Background loops or truncates to match voice length."""
    sr_ratio = len(voice) / max(len(background), 1)

    # Extend or truncate background to voice length
    if len(background) < len(voice):
        repeats = int(np.ceil(sr_ratio))
        bg = np.tile(background, repeats)[:len(voice)]
    else:
        bg = background[:len(voice)]

    voice_out = voice * voice_vol
    bg_out = bg * bg_vol

    if ducking:
        # Compute voice amplitude envelope
        window = np.ones(duck_window) / duck_window
        abs_voice = np.abs(voice_out)
        if len(abs_voice) < duck_window:
            duck_factor = np.full(len(bg_out), duck_level if abs_voice.max() > 0.01 else 1.0)
        else:
            envelope = np.convolve(abs_voice, window, mode="same")
            envelope = np.clip(envelope / (envelope.max() + 1e-8), 0, 1)
            duck_factor = 1.0 - envelope * (1.0 - duck_level)
        bg_out = bg_out[:len(duck_factor)] * duck_factor

    return voice_out + bg_out


def _resample(audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    """Simple linear interpolation resampling."""
    if orig_sr == target_sr:
        return audio
    duration = len(audio) / orig_sr
    target_len = int(duration * target_sr)
    indices = np.linspace(0, len(audio) - 1, target_len)
    return np.interp(indices, np.arange(len(audio)), audio)
