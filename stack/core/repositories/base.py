# stack/core/repositories/base.py
import json
import uuid
from abc import ABC
from datetime import datetime, timezone
from typing import Any

import aiosqlite


class QueryBuilder:
    """Type-safe SQL query builder for common filter patterns."""

    def __init__(self, base_query: str):
        self.base = base_query
        self.conditions: list[str] = []
        self.params: list[Any] = []
        self.order_by: str | None = None
        self.limit_val: int | None = None
        self.offset_val: int | None = None

    def where(self, condition: str, *params: Any) -> "QueryBuilder":
        """Add a WHERE condition."""
        self.conditions.append(condition)
        self.params.extend(params)
        return self

    def where_like(self, field: str, value: str) -> "QueryBuilder":
        """Add a LIKE condition for text search."""
        self.conditions.append(f"{field} LIKE ?")
        self.params.append(f"%{value}%")
        return self

    def where_eq(self, field: str, value: Any) -> "QueryBuilder":
        """Add an equality condition."""
        self.conditions.append(f"{field} = ?")
        self.params.append(value)
        return self

    def where_in(self, field: str, values: list[Any]) -> "QueryBuilder":
        """Add an IN condition."""
        placeholders = ",".join("?" * len(values))
        self.conditions.append(f"{field} IN ({placeholders})")
        self.params.extend(values)
        return self

    def where_date_range(self, field: str, date_from: str | None = None,
                        date_to: str | None = None) -> "QueryBuilder":
        """Add date range conditions."""
        if date_from:
            self.conditions.append(f"{field} >= ?")
            self.params.append(date_from)
        if date_to:
            self.conditions.append(f"{field} <= ?")
            self.params.append(f"{date_to}T23:59:59")
        return self

    def order(self, field: str, desc: bool = True) -> "QueryBuilder":
        """Set ORDER BY clause."""
        direction = "DESC" if desc else "ASC"
        self.order_by = f"{field} {direction}"
        return self

    def paginate(self, limit: int = 50, offset: int = 0) -> "QueryBuilder":
        """Set LIMIT and OFFSET."""
        self.limit_val = limit
        self.offset_val = offset
        return self

    def build(self) -> tuple[str, list[Any]]:
        """Build the final query and parameters."""
        query = self.base
        if self.conditions:
            query += " WHERE " + " AND ".join(self.conditions)
        if self.order_by:
            query += f" ORDER BY {self.order_by}"
        if self.limit_val is not None:
            query += f" LIMIT {self.limit_val}"
        if self.offset_val is not None:
            query += f" OFFSET {self.offset_val}"
        return query, self.params


class BaseRepository(ABC):
    """Base repository with connection management and common utilities."""

    def __init__(self, db_path: str = "stack.db"):
        self.db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self):
        """Establish database connection with optimal settings."""
        if self._conn is None:
            self._conn = await aiosqlite.connect(self.db_path)
            self._conn.row_factory = aiosqlite.Row
            await self._conn.execute("PRAGMA journal_mode=WAL")
            await self._conn.execute("PRAGMA foreign_keys=ON")

    async def close(self):
        """Close database connection."""
        if self._conn:
            await self._conn.close()
            self._conn = None

    def _get_conn(self) -> aiosqlite.Connection:
        """Get the active connection or raise error."""
        if self._conn is None:
            raise RuntimeError("Database not connected. Call connect() first.")
        return self._conn

    async def _execute(self, sql: str, params: tuple | list = ()) -> aiosqlite.Cursor:
        """Execute SQL and return cursor."""
        conn = self._get_conn()
        return await conn.execute(sql, params if isinstance(params, tuple) else tuple(params))

    async def _executemany(self, sql: str, param_list: list[tuple]) -> aiosqlite.Cursor:
        """Execute SQL with multiple parameter sets."""
        conn = self._get_conn()
        return await conn.executemany(sql, param_list)

    async def _commit(self):
        """Commit transaction."""
        await self._get_conn().commit()

    async def _rollback(self):
        """Rollback transaction."""
        await self._get_conn().rollback()

    def _now_iso(self) -> str:
        """Get current UTC timestamp in ISO format."""
        return datetime.now(timezone.utc).isoformat()

    def _short_uuid(self) -> str:
        """Generate a short UUID (8 characters)."""
        return str(uuid.uuid4())[:8]

    def _json_dumps(self, obj: Any) -> str:
        """Serialize object to JSON string."""
        return json.dumps(obj)

    def _json_loads(self, s: str | None) -> Any:
        """Deserialize JSON string to object."""
        return json.loads(s) if s else None

    async def _exists(self, table: str, id_field: str, value: str) -> bool:
        """Check if a record exists by ID."""
        cursor = await self._execute(
            f"SELECT 1 FROM {table} WHERE {id_field} = ? LIMIT 1",
            (value,)
        )
        return await cursor.fetchone() is not None
