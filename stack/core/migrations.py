"""Lightweight migration runner for SQLite."""

import logging

import aiosqlite

logger = logging.getLogger(__name__)


class MigrationRunner:
    def __init__(self, db_path: str, connection=None):
        self.db_path = db_path
        self._conn: aiosqlite.Connection | None = connection

    async def connect(self):
        if self._conn is not None:
            return  # Already have a connection (e.g. shared from Database)
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("""
            CREATE TABLE IF NOT EXISTS _schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
        """)
        await self._conn.commit()

    async def ensure_schema_table(self):
        """Create the _schema_migrations table if it doesn't exist."""
        await self._conn.execute("""
            CREATE TABLE IF NOT EXISTS _schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
        """)

    async def close(self):
        if self._conn:
            await self._conn.close()
            self._conn = None

    async def current_version(self) -> int:
        cursor = await self._conn.execute(
            "SELECT MAX(version) as v FROM _schema_migrations"
        )
        row = await cursor.fetchone()
        return row["v"] if row["v"] is not None else 0

    async def apply(self, sql: str, version: int):
        """Apply a migration in a transaction. Idempotent — skips if already applied."""
        current = await self.current_version()
        if version <= current:
            return
        try:
            await self._conn.execute("BEGIN")
            for statement in sql.split(";"):
                statement = statement.strip()
                if statement:
                    try:
                        await self._conn.execute(statement)
                    except aiosqlite.OperationalError as e:
                        if "duplicate column" in str(e).lower():
                            logger.debug("Skipping idempotent migration: %s", e)
                        else:
                            raise
            await self._conn.execute(
                "INSERT INTO _schema_migrations (version) VALUES (?)",
                (version,),
            )
            await self._conn.commit()
        except Exception:
            await self._conn.rollback()
            raise
