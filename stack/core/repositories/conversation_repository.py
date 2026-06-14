# stack/core/repositories/conversation_repository.py
from __future__ import annotations

from datetime import timedelta
from typing import Any

from stack.core.repositories.base import BaseRepository, QueryBuilder


class ConversationRepository(BaseRepository):
    """Repository for conversation history and activity logging."""

    async def log_activity(self, activity_type: str, title: str,
                          description: str | None = None,
                          service_id: str | None = None,
                          status: str = "info",
                          metadata: dict | None = None,
                          ) -> str:
        """Log an activity event. Returns the activity ID."""
        activity_id = self._short_uuid()
        now = self._now_iso()

        await self._execute(
            """INSERT INTO activity_log (id, timestamp, type, title, description, service_id, status, metadata)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                activity_id,
                now,
                activity_type,
                title,
                description,
                service_id,
                status,
                self._json_dumps(metadata) if metadata else None,
            ),
        )
        await self._commit()
        return activity_id

    async def get_activities(self, limit: int = 50, offset: int = 0,
                           activity_type: str | None = None,
                           service_id: str | None = None,
                           ) -> list[dict[str, Any]]:
        """Get activity log entries with optional filtering."""
        builder = QueryBuilder("SELECT * FROM activity_log")

        if activity_type:
            builder.where_eq("type", activity_type)
        if service_id:
            builder.where_eq("service_id", service_id)

        builder.order("timestamp", desc=True).paginate(limit, offset)
        query, params = builder.build()

        cursor = await self._execute(query, params)
        rows = await cursor.fetchall()

        return [
            {
                "id": row["id"],
                "timestamp": row["timestamp"],
                "type": row["type"],
                "title": row["title"],
                "description": row["description"],
                "service_id": row["service_id"],
                "status": row["status"],
                "metadata": self._json_loads(row["metadata"]) if row["metadata"] else None,
            }
            for row in rows
        ]

    async def cleanup_old_activities(self, max_age_days: int = 30) -> int:
        """Delete activities older than max_age_days. Returns count deleted."""
        cutoff = (self._now_iso().replace(tzinfo=None) - timedelta(days=max_age_days)).isoformat()
        cursor = await self._execute(
            "DELETE FROM activity_log WHERE timestamp < ?",
            (cutoff,)
        )
        await self._commit()
        return cursor.rowcount

    async def get_activity_stats(self, days: int = 7) -> dict[str, int]:
        """Get activity statistics for the last N days."""
        builder = QueryBuilder("SELECT type, status, COUNT(*) as count FROM activity_log")
        date_from = (self._now_iso()[:10] if "T" in self._now_iso() else self._now_iso())
        # Simplify date calculation
        from datetime import datetime, timezone
        cutoff_dt = datetime.now(timezone.utc) - timedelta(days=days)
        date_from = cutoff_dt.isoformat()[:10]
        builder.where_date_range("timestamp", date_from=date_from)
        query, params = builder.build()

        cursor = await self._execute(f"{query} GROUP BY type, status", params)
        rows = await cursor.fetchall()

        return {
            f"{row['type']}_{row['status']}": row['count']
            for row in rows
        }
