"""Simple in-memory cache for TTS synthesis results.
Avoids redundant generation when the same text+params+voice is requested.
"""
import hashlib
import time
from collections import OrderedDict


class TTSCache:
    """LRU cache for TTS audio responses. Thread-safe for asyncio (single-threaded event loop)."""

    def __init__(self, max_size: int = 100, ttl_seconds: int = 3600):
        self._cache: OrderedDict[str, tuple[bytes, str, float]] = OrderedDict()  # key -> (audio_bytes, content_type, timestamp)
        self._max_size = max_size
        self._ttl = ttl_seconds

    def _make_key(self, text: str, ref_text: str, speed: float, cfg_strength: float,
                  nfe_step: int, preset_id: str, output_format: str) -> str:
        payload = f"{text}|{ref_text}|{speed}|{cfg_strength}|{nfe_step}|{preset_id}|{output_format}"
        return hashlib.md5(payload.encode()).hexdigest()

    def get(self, text, ref_text, speed, cfg_strength, nfe_step, preset_id, output_format="wav") -> tuple[bytes, str] | None:
        key = self._make_key(text, ref_text, speed, cfg_strength, nfe_step, preset_id, output_format)
        if key in self._cache:
            audio, content_type, ts = self._cache[key]
            if time.monotonic() - ts < self._ttl:
                self._cache.move_to_end(key)  # LRU
                return audio, content_type
            else:
                del self._cache[key]  # expired
        return None

    def put(self, text, ref_text, speed, cfg_strength, nfe_step, preset_id, output_format, audio: bytes, content_type: str):
        key = self._make_key(text, ref_text, speed, cfg_strength, nfe_step, preset_id, output_format)
        self._cache[key] = (audio, content_type, time.monotonic())
        self._cache.move_to_end(key)
        while len(self._cache) > self._max_size:
            self._cache.popitem(last=False)  # evict oldest

    def clear(self):
        self._cache.clear()

    @property
    def size(self) -> int:
        return len(self._cache)


# Module-level singleton
tts_cache = TTSCache()
