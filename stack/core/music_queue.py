"""Priority queue for music generation requests.

Tracks queued requests with position and estimated wait time.
Supports concurrent slot limits.
"""
import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("stack.music")

DEFAULT_MAX_CONCURRENT = 2


@dataclass
class QueueEntry:
    """A single entry in the generation queue."""
    id: str
    config: Any  # MusicConfig (avoid circular import)
    priority: int
    position: int
    enqueued_at: float
    started_at: float | None = None


class MusicQueue:
    """Priority queue for music generation with concurrency limits."""

    def __init__(self, max_concurrent: int = DEFAULT_MAX_CONCURRENT):
        self._queue: list[QueueEntry] = []
        self._max_concurrent = max_concurrent
        self._running: set[str] = set()
        self._lock = asyncio.Lock()

    def enqueue(self, config: Any, priority: int = 0) -> str:
        """Add a request to the queue.

        Args:
            config: MusicConfig object with generation parameters
            priority: Higher values = higher priority (default 0)

        Returns:
            queue_id: Unique identifier for this queued request
        """
        queue_id = str(uuid.uuid4())[:8]
        entry = QueueEntry(
            id=queue_id,
            config=config,
            priority=priority,
            position=len(self._queue),
            enqueued_at=time.monotonic(),
        )
        self._queue.append(entry)
        # Sort by priority (descending) within pending entries
        self._sort_queue()
        logger.info("Music queue: enqueued %s (priority %d), position %d", queue_id, priority, entry.position)
        return queue_id

    def get_position(self, queue_id: str) -> int:
        """Get current position in queue for a request.

        Returns 0 if currently running, -1 if not found.
        """
        if queue_id in self._running:
            return 0  # Currently processing

        for idx, entry in enumerate(self._queue):
            if entry.id == queue_id:
                return idx + 1  # 1-indexed position
        return -1  # Not found

    def get_estimated_wait(self, queue_id: str) -> float:
        """Estimate wait time in seconds for a queued request.

        Returns 0.0 if running or not found.
        """
        position = self.get_position(queue_id)
        if position <= 0:
            return 0.0

        # Estimate: 30s per pending generation ahead in queue
        # This is a rough estimate; actual time depends on duration
        return (position - 1) * 30.0

    async def get_next(self) -> tuple[str, Any] | None:
        """Get the next pending request, marking it as running.

        Returns (queue_id, config) or None if queue empty or at concurrent limit.

        This method is async for lock acquisition.
        """
        async with self._lock:
            if len(self._running) >= self._max_concurrent:
                logger.debug("Music queue: at concurrent limit %d", self._max_concurrent)
                return None

            if not self._queue:
                logger.debug("Music queue: empty")
                return None

            entry = self._queue.pop(0)
            entry.started_at = time.monotonic()
            self._running.add(entry.id)

            # Update positions for remaining entries
            for idx, remaining in enumerate(self._queue):
                remaining.position = idx

            logger.info("Music queue: started %s (priority %d)", entry.id, entry.priority)
            return entry.id, entry.config

    def mark_done(self, queue_id: str):
        """Mark a running request as complete.

        Releases the concurrent slot.
        """
        if queue_id in self._running:
            self._running.discard(queue_id)
            logger.info("Music queue: completed %s", queue_id)

    def mark_failed(self, queue_id: str):
        """Mark a running request as failed.

        Releases the concurrent slot.
        """
        if queue_id in self._running:
            self._running.discard(queue_id)
            logger.warning("Music queue: failed %s", queue_id)

    def cancel(self, queue_id: str) -> bool:
        """Cancel a queued request.

        Returns True if cancelled, False if not found or already running.
        """
        # Can't cancel running requests
        if queue_id in self._running:
            logger.warning("Music queue: cannot cancel running request %s", queue_id)
            return False

        for idx, entry in enumerate(self._queue):
            if entry.id == queue_id:
                self._queue.pop(idx)
                # Update positions
                for i, remaining in enumerate(self._queue[idx:]):
                    remaining.position = idx + i
                logger.info("Music queue: cancelled %s", queue_id)
                return True
        return False

    def get_status(self) -> dict:
        """Get overall queue status."""
        pending = [
            {
                "id": e.id,
                "priority": e.priority,
                "position": e.position,
                "enqueued_at": e.enqueued_at,
                "wait_seconds": time.monotonic() - e.enqueued_at,
            }
            for e in self._queue
        ]
        running = [
            {
                "id": qid,
                "running_seconds": time.monotonic() - (e.started_at if e.started_at else time.monotonic()),
            }
            for qid, e in [(qid, None) for qid in self._running]
        ]
        return {
            "pending": pending,
            "running": list(self._running),
            "max_concurrent": self._max_concurrent,
            "queue_length": len(self._queue),
        }

    def _sort_queue(self):
        """Sort queue by priority (descending)."""
        self._queue.sort(key=lambda e: e.priority, reverse=True)
        # Update positions after sorting
        for idx, entry in enumerate(self._queue):
            entry.position = idx

    def clear(self):
        """Clear all pending entries (does not affect running)."""
        count = len(self._queue)
        self._queue.clear()
        logger.info("Music queue: cleared %d pending entries", count)


# Module-level singleton
music_queue = MusicQueue()
