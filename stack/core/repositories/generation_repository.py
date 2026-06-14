# stack/core/repositories/generation_repository.py
from __future__ import annotations

import re
from typing import Any

from stack.models import GenerationRecord, PronunciationEntry
from stack.core.repositories.base import BaseRepository, QueryBuilder


class GenerationRepository(BaseRepository):
    """Repository for generation history (voice TTS)."""

    async def save(self, text: str, audio_path: str, duration_seconds: float = 0,
                  preset_id: str | None = None, ref_text: str = "",
                  params: dict | None = None, tags: list[str] | None = None,
                  ) -> GenerationRecord:
        """Save a voice generation record."""
        record = GenerationRecord(
            id=self._short_uuid(),
            text=text,
            preset_id=preset_id,
            ref_text=ref_text,
            params=params or {},
            audio_path=audio_path,
            created_at=self._now_iso(),
            duration_seconds=duration_seconds,
            tags=tags or [],
        )
        await self._execute(
            """INSERT INTO generation_history
               (id, text, preset_id, ref_text, params, audio_path, created_at,
                starred, duration_seconds, tags)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)""",
            (
                record.id, record.text, record.preset_id, record.ref_text,
                self._json_dumps(record.params), record.audio_path, record.created_at,
                record.duration_seconds, self._json_dumps(record.tags),
            ),
        )
        await self._commit()
        return record

    async def get(self, gen_id: str) -> GenerationRecord | None:
        """Get a single generation by ID."""
        cursor = await self._execute(
            "SELECT * FROM generation_history WHERE id = ?",
            (gen_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_generation(row) if row else None

    async def list(self, starred_only: bool = False, limit: int = 50,
                 offset: int = 0, preset_id: str | None = None,
                 search: str | None = None) -> list[GenerationRecord]:
        """List generations with optional filtering."""
        builder = QueryBuilder("SELECT * FROM generation_history")

        if starred_only:
            builder.where_eq("starred", 1)
        if preset_id:
            builder.where_eq("preset_id", preset_id)
        if search:
            builder.where_like("text", search)

        builder.order("created_at", desc=True).paginate(limit, offset)
        query, params = builder.build()

        cursor = await self._execute(query, params)
        rows = await cursor.fetchall()
        return [self._row_to_generation(r) for r in rows]

    async def delete(self, gen_id: str) -> bool:
        """Delete a generation by ID. Returns True if deleted."""
        cursor = await self._execute(
            "DELETE FROM generation_history WHERE id = ?",
            (gen_id,)
        )
        await self._commit()
        return cursor.rowcount > 0

    async def update(self, gen_id: str, starred: bool | None = None,
                    tags: list[str] | None = None) -> bool:
        """Update generation fields."""
        updates = []
        params = []

        if starred is not None:
            updates.append("starred = ?")
            params.append(int(starred))
        if tags is not None:
            updates.append("tags = ?")
            params.append(self._json_dumps(tags))

        if not updates:
            return False

        params.append(gen_id)
        await self._execute(
            f"UPDATE generation_history SET {', '.join(updates)} WHERE id = ?",
            tuple(params),
        )
        await self._commit()
        return True

    def _row_to_generation(self, row) -> GenerationRecord:
        """Convert database row to GenerationRecord."""
        return GenerationRecord(
            id=row["id"],
            text=row["text"],
            preset_id=row["preset_id"],
            ref_text=row["ref_text"] or "",
            params=self._json_loads(row["params"]) or {},
            audio_path=row["audio_path"],
            created_at=row["created_at"],
            starred=bool(row["starred"]),
            duration_seconds=row["duration_seconds"] or 0,
            tags=self._json_loads(row["tags"]) or [],
        )


class PronunciationRepository(BaseRepository):
    """Repository for pronunciation dictionary."""

    async def add(self, word: str, replacement: str,
                 description: str = "") -> PronunciationEntry:
        """Add a pronunciation entry."""
        entry = PronunciationEntry(
            id=self._short_uuid(),
            word=word,
            replacement=replacement,
            description=description,
            created_at=self._now_iso(),
        )
        await self._execute(
            """INSERT INTO pronunciation_dict (id, word, replacement, description, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (entry.id, entry.word, entry.replacement, entry.description, entry.created_at),
        )
        await self._commit()
        return entry

    async def get(self, entry_id: str) -> PronunciationEntry | None:
        """Get a single entry by ID."""
        cursor = await self._execute(
            "SELECT * FROM pronunciation_dict WHERE id = ?",
            (entry_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_pronunciation(row) if row else None

    async def list(self, limit: int = 50, offset: int = 0) -> list[PronunciationEntry]:
        """List all pronunciation entries."""
        cursor = await self._execute(
            "SELECT * FROM pronunciation_dict ORDER BY word LIMIT ? OFFSET ?",
            (limit, offset)
        )
        rows = await cursor.fetchall()
        return [self._row_to_pronunciation(r) for r in rows]

    async def update(self, entry_id: str, word: str | None = None,
                    replacement: str | None = None, description: str | None = None,
                    ) -> bool:
        """Update pronunciation entry fields."""
        if word is not None:
            await self._execute(
                "UPDATE pronunciation_dict SET word = ? WHERE id = ?",
                (word, entry_id)
            )
        if replacement is not None:
            await self._execute(
                "UPDATE pronunciation_dict SET replacement = ? WHERE id = ?",
                (replacement, entry_id)
            )
        if description is not None:
            await self._execute(
                "UPDATE pronunciation_dict SET description = ? WHERE id = ?",
                (description, entry_id)
            )
        await self._commit()
        return True

    async def delete(self, entry_id: str) -> bool:
        """Delete a pronunciation entry."""
        cursor = await self._execute(
            "DELETE FROM pronunciation_dict WHERE id = ?",
            (entry_id,)
        )
        await self._commit()
        return cursor.rowcount > 0

    async def apply_to_text(self, text: str) -> str:
        """Apply all pronunciation rules to text."""
        cursor = await self._execute(
            "SELECT word, replacement FROM pronunciation_dict"
        )
        rows = await cursor.fetchall()
        for row in rows:
            pattern = re.compile(
                r"\b" + re.escape(row["word"]) + r"\b", re.IGNORECASE
            )
            text = pattern.sub(row["replacement"], text)
        return text

    def _row_to_pronunciation(self, row) -> PronunciationEntry:
        """Convert database row to PronunciationEntry."""
        return PronunciationEntry(
            id=row["id"],
            word=row["word"],
            replacement=row["replacement"],
            description=row["description"] or "",
            created_at=row["created_at"],
        )
