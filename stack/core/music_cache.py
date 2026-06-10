"""LRU response cache for music generations.

Avoids redundant generation when the same config+seed is requested.
Only caches deterministic generations (where seed is set).
"""
import hashlib
import logging
import time
from collections import OrderedDict

logger = logging.getLogger("stack.music")


class MusicCache:
    """LRU cache for music generation results. Thread-safe for asyncio (single-threaded event loop)."""

    def __init__(self, max_size: int = 50, ttl_seconds: int = 7200):
        self._cache: OrderedDict[str, tuple[str, str, float]] = OrderedDict()  # key -> (generation_id, audio_path, timestamp)
        self._max_size = max_size
        self._ttl = ttl_seconds

    def _make_key(
        self,
        caption: str,
        lyrics: str,
        bpm: int,
        duration: int,
        key: str,
        time_signature: str,
        seed: int | None,
        lora_name: str | None,
        lora_strength: float,
    ) -> str:
        """Generate cache key from generation parameters."""
        payload = f"{caption}|{lyrics}|{bpm}|{duration}|{key}|{time_signature}|{seed}|{lora_name}|{lora_strength}"
        return hashlib.md5(payload.encode()).hexdigest()

    def get(
        self,
        caption: str,
        lyrics: str,
        bpm: int,
        duration: int,
        key: str,
        time_signature: str,
        seed: int | None,
        lora_name: str | None = None,
        lora_strength: float = 1.0,
    ) -> tuple[str, str] | None:
        """Check cache for matching generation.

        Returns (generation_id, audio_path) if found and valid, None otherwise.
        Only returns hits if seed is set (deterministic generations).
        """
        if seed is None:
            return None

        key = self._make_key(caption, lyrics, bpm, duration, key, time_signature, seed, lora_name, lora_strength)
        if key in self._cache:
            gen_id, audio_path, ts = self._cache[key]
            if time.monotonic() - ts < self._ttl:
                self._cache.move_to_end(key)  # LRU
                logger.debug("Music cache hit: %s -> %s", key, gen_id)
                return gen_id, audio_path
            else:
                del self._cache[key]  # expired
                logger.debug("Music cache entry expired: %s", key)
        return None

    def put(
        self,
        caption: str,
        lyrics: str,
        bpm: int,
        duration: int,
        key: str,
        time_signature: str,
        seed: int | None,
        generation_id: str,
        audio_path: str,
        lora_name: str | None = None,
        lora_strength: float = 1.0,
    ):
        """Cache a generation result.

        Only caches if seed is set (deterministic generations).
        """
        if seed is None:
            logger.debug("Skipping cache for non-deterministic generation (no seed)")
            return

        key = self._make_key(caption, lyrics, bpm, duration, key, time_signature, seed, lora_name, lora_strength)
        self._cache[key] = (generation_id, audio_path, time.monotonic())
        self._cache.move_to_end(key)
        while len(self._cache) > self._max_size:
            evicted = self._cache.popitem(last=False)  # evict oldest
            logger.debug("Music cache evicted: %s", evicted[0])
        logger.debug("Music cache stored: %s -> %s", key, generation_id)

    def clear(self):
        """Clear all cache entries."""
        self._cache.clear()
        logger.debug("Music cache cleared")

    @property
    def size(self) -> int:
        """Return current cache size."""
        return len(self._cache)


# Module-level singleton
music_cache = MusicCache()
