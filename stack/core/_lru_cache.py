"""Generic OrderedDict-based LRU + TTL cache.

Owns the shared eviction / TTL / move_to_end machinery used by the
music, image, and tts caches. Callers compute their own typed cache key
(via their own ``_make_key``) and store an arbitrary value tuple.

Thread-safe for asyncio (single-threaded event loop).
"""
import time
from collections import OrderedDict
from typing import Generic, TypeVar

V = TypeVar("V")


class LRUCache(Generic[V]):
    """LRU cache with TTL expiry over an OrderedDict[str, (value, timestamp)]."""

    def __init__(self, max_size: int, ttl: int):
        self._cache: "OrderedDict[str, tuple[V, float]]" = OrderedDict()
        self._max_size = max_size
        self._ttl = ttl

    def get_by_key(self, key: str) -> V | None:
        """Return the cached value for ``key`` if present and unexpired.

        On a hit, refreshes LRU order. On an expired entry, deletes it and
        returns None.
        """
        if key in self._cache:
            value, ts = self._cache[key]
            if time.monotonic() - ts < self._ttl:
                self._cache.move_to_end(key)  # LRU
                return value
            else:
                del self._cache[key]  # expired
        return None

    def put_by_key(self, key: str, value: V) -> list[str]:
        """Store ``value`` under ``key`` and evict oldest entries past max_size.

        Returns the list of evicted keys (oldest-first) so callers can log them.
        """
        self._cache[key] = (value, time.monotonic())
        self._cache.move_to_end(key)
        evicted: list[str] = []
        while len(self._cache) > self._max_size:
            evicted_key, _ = self._cache.popitem(last=False)  # evict oldest
            evicted.append(evicted_key)
        return evicted

    def clear(self):
        """Clear all cache entries."""
        self._cache.clear()

    @property
    def size(self) -> int:
        """Return current cache size."""
        return len(self._cache)
