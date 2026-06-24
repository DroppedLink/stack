"""Simple in-memory cache for TTS synthesis results.
Avoids redundant generation when the same text+params+voice is requested.
"""
import hashlib

from stack.core._lru_cache import LRUCache


class TTSCache:
    """LRU cache for TTS audio responses. Thread-safe for asyncio (single-threaded event loop)."""

    def __init__(self, max_size: int = 100, ttl_seconds: int = 3600):
        # value -> (audio_bytes, content_type)
        self._cache: LRUCache[tuple[bytes, str]] = LRUCache(max_size, ttl_seconds)

    def _make_key(self, text: str, ref_text: str, speed: float, cfg_strength: float,
                  nfe_step: int, preset_id: str, output_format: str) -> str:
        payload = f"{text}|{ref_text}|{speed}|{cfg_strength}|{nfe_step}|{preset_id}|{output_format}"
        return hashlib.md5(payload.encode()).hexdigest()

    def get(self, text, ref_text, speed, cfg_strength, nfe_step, preset_id, output_format="wav") -> tuple[bytes, str] | None:
        key = self._make_key(text, ref_text, speed, cfg_strength, nfe_step, preset_id, output_format)
        return self._cache.get_by_key(key)

    def put(self, text, ref_text, speed, cfg_strength, nfe_step, preset_id, output_format, audio: bytes, content_type: str):
        key = self._make_key(text, ref_text, speed, cfg_strength, nfe_step, preset_id, output_format)
        self._cache.put_by_key(key, (audio, content_type))

    def clear(self):
        self._cache.clear()

    @property
    def size(self) -> int:
        return self._cache.size


# Module-level singleton
tts_cache = TTSCache()
