"""LRU response cache for music generations.

Avoids redundant generation when the same config+seed is requested.
Only caches deterministic generations (where seed is set).
"""
import hashlib
import logging

from stack.core._lru_cache import LRUCache

logger = logging.getLogger("stack.music")


class MusicCache:
    """LRU cache for music generation results. Thread-safe for asyncio (single-threaded event loop)."""

    def __init__(self, max_size: int = 50, ttl_seconds: int = 7200):
        # value -> (generation_id, audio_path)
        self._cache: LRUCache[tuple[str, str]] = LRUCache(max_size, ttl_seconds)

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
        result = self._cache.get_by_key(key)
        if result is not None:
            gen_id, _audio_path = result
            logger.debug("Music cache hit: %s -> %s", key, gen_id)
        return result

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
        evicted = self._cache.put_by_key(key, (generation_id, audio_path))
        for evicted_key in evicted:
            logger.debug("Music cache evicted: %s", evicted_key)
        logger.debug("Music cache stored: %s -> %s", key, generation_id)

    def clear(self):
        """Clear all cache entries."""
        self._cache.clear()
        logger.debug("Music cache cleared")

    @property
    def size(self) -> int:
        """Return current cache size."""
        return self._cache.size


# Module-level singleton
music_cache = MusicCache()
