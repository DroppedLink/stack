import json
import uuid

import aiosqlite

import re
from datetime import datetime, timezone
from pathlib import Path

from stack.models import (
    Backend,
    GenerationRecord,
    ModelInfo,
    ModelStatus,
    ModelType,
    PronunciationEntry,
)

class Database:
    def __init__(self, db_path: str = "stack.db"):
        self.db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self):
        try:
            self._conn = await aiosqlite.connect(self.db_path)
            self._conn.row_factory = aiosqlite.Row
            await self._conn.execute("PRAGMA journal_mode=WAL")

            # Run pending migrations
            from stack.core.migrations import MigrationRunner
            runner = MigrationRunner(self.db_path, connection=self._conn)
            await runner.ensure_schema_table()
            current = await runner.current_version()

            migrations_dir = Path(__file__).parent / "migrations"
            if migrations_dir.is_dir():
                sql_files = sorted(migrations_dir.glob("*.sql"))
                for sql_file in sql_files:
                    try:
                        version = int(sql_file.stem.split("_")[0])
                    except (ValueError, IndexError):
                        continue
                    if version > current:
                        await runner.apply(sql_file.read_text(), version)

            await self._conn.commit()
        except Exception:
            if self._conn:
                await self._conn.close()
                self._conn = None
            raise

    async def close(self):
        if self._conn:
            await self._conn.close()
            self._conn = None

    async def upsert_model(self, model: ModelInfo):
        try:
            await self._conn.execute(
                """INSERT OR REPLACE INTO models
                   (id, name, type, path, backend, size_disk, estimated_vram,
                    quantization, parameters, status, endpoint, priority, capabilities)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    model.id, model.name, model.type.value, model.path,
                    model.backend.value, model.size_disk, model.estimated_vram,
                    model.quantization, model.parameters, model.status.value,
                    model.endpoint, model.priority, json.dumps(model.capabilities),
                ),
            )
            await self._conn.commit()
        except Exception:
            await self._conn.rollback()
            raise

    async def get_model(self, model_id: str) -> ModelInfo | None:
        cursor = await self._conn.execute(
            "SELECT * FROM models WHERE id = ?", (model_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_model(row) if row else None

    async def list_models(self, limit: int = 200, offset: int = 0) -> list[ModelInfo]:
        cursor = await self._conn.execute("SELECT * FROM models ORDER BY name LIMIT ? OFFSET ?", (limit, offset))
        rows = await cursor.fetchall()
        return [self._row_to_model(row) for row in rows]

    async def delete_model(self, model_id: str):
        await self._conn.execute(
            "DELETE FROM models WHERE id = ?", (model_id,)
        )
        await self._conn.commit()

    async def update_status(
        self, model_id: str, status: ModelStatus, endpoint: str = ""
    ):
        await self._conn.execute(
            "UPDATE models SET status = ?, endpoint = ? WHERE id = ?",
            (status.value, endpoint, model_id),
        )
        await self._conn.commit()

    @staticmethod
    def _row_to_model(row) -> ModelInfo:
        return ModelInfo(
            id=row["id"],
            name=row["name"],
            type=ModelType(row["type"]),
            path=row["path"],
            backend=Backend(row["backend"]),
            size_disk=row["size_disk"],
            estimated_vram=row["estimated_vram"],
            quantization=row["quantization"],
            parameters=row["parameters"],
            status=ModelStatus(row["status"]),
            endpoint=row["endpoint"],
            priority=row["priority"],
            capabilities=json.loads(row["capabilities"]),
        )

    # --- Generation History ---

    async def save_generation(
        self, text: str, audio_path: str, duration_seconds: float = 0,
        preset_id: str | None = None, ref_text: str = "",
        params: dict | None = None, tags: list[str] | None = None,
    ) -> GenerationRecord:
        record = GenerationRecord(
            id=str(uuid.uuid4())[:8],
            text=text,
            preset_id=preset_id,
            ref_text=ref_text,
            params=params or {},
            audio_path=audio_path,
            created_at=datetime.now(timezone.utc).isoformat(),
            duration_seconds=duration_seconds,
            tags=tags or [],
        )
        await self._conn.execute(
            """INSERT INTO generation_history
               (id, text, preset_id, ref_text, params, audio_path, created_at,
                starred, duration_seconds, tags)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)""",
            (
                record.id, record.text, record.preset_id, record.ref_text,
                json.dumps(record.params), record.audio_path, record.created_at,
                record.duration_seconds, json.dumps(record.tags),
            ),
        )
        await self._conn.commit()
        return record

    async def list_generations(self, starred_only: bool = False, limit: int = 50, offset: int = 0) -> list[GenerationRecord]:
        base = "SELECT * FROM generation_history"
        where = " WHERE starred = 1" if starred_only else ""
        q = f"{base}{where} ORDER BY created_at DESC LIMIT ? OFFSET ?"
        cursor = await self._conn.execute(q, (limit, offset))
        rows = await cursor.fetchall()
        return [self._row_to_generation(r) for r in rows]

    async def get_generation(self, gen_id: str) -> GenerationRecord | None:
        cursor = await self._conn.execute(
            "SELECT * FROM generation_history WHERE id = ?", (gen_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_generation(row) if row else None

    async def delete_generation(self, gen_id: str):
        await self._conn.execute(
            "DELETE FROM generation_history WHERE id = ?", (gen_id,)
        )
        await self._conn.commit()

    _GENERATION_UPDATE_COLUMNS = {"starred", "tags"}

    async def update_generation(self, gen_id: str, starred: bool | None = None, tags: list[str] | None = None):
        updates = []
        params = []
        if starred is not None:
            updates.append("starred = ?")
            params.append(int(starred))
        if tags is not None:
            updates.append("tags = ?")
            params.append(json.dumps(tags))
        if updates:
            assert all(c.split()[0] in self._GENERATION_UPDATE_COLUMNS for c in updates)
            params.append(gen_id)
            await self._conn.execute(
                f"UPDATE generation_history SET {', '.join(updates)} WHERE id = ?",
                params,
            )
            await self._conn.commit()

    @staticmethod
    def _row_to_generation(row) -> GenerationRecord:
        return GenerationRecord(
            id=row["id"],
            text=row["text"],
            preset_id=row["preset_id"],
            ref_text=row["ref_text"] or "",
            params=json.loads(row["params"]) if row["params"] else {},
            audio_path=row["audio_path"],
            created_at=row["created_at"],
            starred=bool(row["starred"]),
            duration_seconds=row["duration_seconds"] or 0,
            tags=json.loads(row["tags"]) if row["tags"] else [],
        )

    # --- Pronunciation Dictionary ---

    async def add_pronunciation(
        self, word: str, replacement: str, description: str = "",
    ) -> PronunciationEntry:
        entry = PronunciationEntry(
            id=str(uuid.uuid4())[:8],
            word=word,
            replacement=replacement,
            description=description,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        await self._conn.execute(
            """INSERT INTO pronunciation_dict (id, word, replacement, description, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (entry.id, entry.word, entry.replacement, entry.description, entry.created_at),
        )
        await self._conn.commit()
        return entry

    async def list_pronunciations(self, limit: int = 50, offset: int = 0) -> list[PronunciationEntry]:
        cursor = await self._conn.execute(
            "SELECT * FROM pronunciation_dict ORDER BY word LIMIT ? OFFSET ?", (limit, offset)
        )
        rows = await cursor.fetchall()
        return [self._row_to_pronunciation(r) for r in rows]

    async def get_pronunciation(self, entry_id: str) -> PronunciationEntry | None:
        cursor = await self._conn.execute(
            "SELECT * FROM pronunciation_dict WHERE id = ?", (entry_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_pronunciation(row) if row else None

    async def update_pronunciation(
        self, entry_id: str, word: str | None = None,
        replacement: str | None = None, description: str | None = None,
    ):
        try:
            if word is not None:
                await self._conn.execute(
                    "UPDATE pronunciation_dict SET word = ? WHERE id = ?", (word, entry_id)
                )
            if replacement is not None:
                await self._conn.execute(
                    "UPDATE pronunciation_dict SET replacement = ? WHERE id = ?",
                    (replacement, entry_id),
                )
            if description is not None:
                await self._conn.execute(
                    "UPDATE pronunciation_dict SET description = ? WHERE id = ?",
                    (description, entry_id),
                )
            await self._conn.commit()
        except Exception:
            await self._conn.rollback()
            raise

    async def delete_pronunciation(self, entry_id: str):
        await self._conn.execute(
            "DELETE FROM pronunciation_dict WHERE id = ?", (entry_id,)
        )
        await self._conn.commit()

    async def apply_pronunciations(self, text: str) -> str:
        cursor = await self._conn.execute(
            "SELECT word, replacement FROM pronunciation_dict"
        )
        rows = await cursor.fetchall()
        for row in rows:
            pattern = re.compile(
                r"\b" + re.escape(row["word"]) + r"\b", re.IGNORECASE
            )
            text = pattern.sub(row["replacement"], text)
        return text

    @staticmethod
    def _row_to_pronunciation(row) -> PronunciationEntry:
        return PronunciationEntry(
            id=row["id"],
            word=row["word"],
            replacement=row["replacement"],
            description=row["description"] or "",
            created_at=row["created_at"],
        )

    # --- Ambient Tracks ---

    async def add_ambient_track(
        self, name: str, file_path: str, category: str = "", duration_seconds: float = 0,
    ) -> dict:
        track_id = str(uuid.uuid4())[:8]
        now = datetime.now(timezone.utc).isoformat()
        await self._conn.execute(
            """INSERT INTO ambient_tracks (id, name, category, file_path, duration_seconds, volume, created_at)
               VALUES (?, ?, ?, ?, ?, 0.3, ?)""",
            (track_id, name, category, file_path, duration_seconds, now),
        )
        await self._conn.commit()
        return {"id": track_id, "name": name, "category": category, "file_path": file_path, "duration_seconds": duration_seconds, "volume": 0.3}

    async def list_ambient_tracks(self, limit: int = 50, offset: int = 0) -> list[dict]:
        cursor = await self._conn.execute("SELECT * FROM ambient_tracks ORDER BY name LIMIT ? OFFSET ?", (limit, offset))
        rows = await cursor.fetchall()
        return [
            {"id": r["id"], "name": r["name"], "category": r["category"] or "",
             "file_path": r["file_path"], "duration_seconds": r["duration_seconds"] or 0, "volume": r["volume"] or 0.3}
            for r in rows
        ]

    async def delete_ambient_track(self, track_id: str):
        await self._conn.execute("DELETE FROM ambient_tracks WHERE id = ?", (track_id,))
        await self._conn.commit()

    # --- Music Presets ---

    async def save_music_preset(self, name: str, config: "MusicConfig") -> "MusicPreset":
        from stack.models import MusicPreset
        preset_id = str(uuid.uuid4())[:8]
        now = datetime.now(timezone.utc).isoformat()
        await self._conn.execute(
            """INSERT INTO music_presets
               (id, name, title, lyrics, genre, sub_style, tempo, mood,
                instrumentation, duration, language, created_at, updated_at,
                caption, vocal_description, key, time_signature, instrumental,
                inference_steps, guidance_scale, negative_prompt, solver, bitrate,
                lora_name, lora_strength)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                       ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (preset_id, name, config.title, config.lyrics, config.genre,
             config.sub_style, config.tempo, config.mood, config.instrumentation,
             config.duration, config.language, now, now,
             config.caption, config.vocal_description, config.key,
             config.time_signature, int(config.instrumental),
             config.inference_steps, config.guidance_scale, config.negative_prompt,
             config.solver, config.bitrate,
             config.lora_name, config.lora_strength),
        )
        await self._conn.commit()
        return MusicPreset(id=preset_id, name=name, config=config, created_at=now, updated_at=now)

    async def list_music_presets(self, limit: int = 50, offset: int = 0) -> list["MusicPreset"]:
        from stack.models import MusicPreset, MusicConfig
        cursor = await self._conn.execute("SELECT * FROM music_presets ORDER BY name LIMIT ? OFFSET ?", (limit, offset))
        rows = await cursor.fetchall()
        return [self._row_to_music_preset(r) for r in rows]

    async def get_music_preset(self, preset_id: str) -> "MusicPreset | None":
        cursor = await self._conn.execute(
            "SELECT * FROM music_presets WHERE id = ?", (preset_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_music_preset(row) if row else None

    async def update_music_preset(self, preset_id: str, name: str | None = None,
                                   config: "MusicConfig | None" = None) -> "MusicPreset | None":
        from stack.models import MusicConfig
        now = datetime.now(timezone.utc).isoformat()
        try:
            if name is not None:
                await self._conn.execute(
                    "UPDATE music_presets SET name = ?, updated_at = ? WHERE id = ?",
                    (name, now, preset_id),
                )
            if config is not None:
                await self._conn.execute(
                    """UPDATE music_presets
                       SET title=?, lyrics=?, genre=?, sub_style=?, tempo=?,
                           mood=?, instrumentation=?, duration=?, language=?, updated_at=?,
                           caption=?, vocal_description=?, key=?, time_signature=?,
                           instrumental=?, inference_steps=?, guidance_scale=?,
                           negative_prompt=?, solver=?, bitrate=?,
                           lora_name=?, lora_strength=?
                       WHERE id = ?""",
                    (config.title, config.lyrics, config.genre, config.sub_style,
                     config.tempo, config.mood, config.instrumentation, config.duration,
                     config.language, now,
                     config.caption, config.vocal_description, config.key,
                     config.time_signature, int(config.instrumental),
                     config.inference_steps, config.guidance_scale, config.negative_prompt,
                     config.solver, config.bitrate,
                     config.lora_name, config.lora_strength,
                     preset_id),
                )
            await self._conn.commit()
        except Exception:
            await self._conn.rollback()
            raise
        return await self.get_music_preset(preset_id)

    async def delete_music_preset(self, preset_id: str):
        await self._conn.execute(
            "DELETE FROM music_presets WHERE id = ?", (preset_id,)
        )
        await self._conn.commit()

    @staticmethod
    def _row_to_music_preset(row) -> "MusicPreset":
        from stack.models import MusicPreset, MusicConfig
        keys = row.keys()
        return MusicPreset(
            id=row["id"],
            name=row["name"],
            config=MusicConfig(
                title=row["title"] or "",
                lyrics=row["lyrics"] or "",
                caption=row["caption"] if "caption" in keys else "",
                genre=row["genre"] or "",
                sub_style=row["sub_style"] or "",
                tempo=row["tempo"] or "120",
                mood=row["mood"] or "",
                instrumentation=row["instrumentation"] or "",
                vocal_description=row["vocal_description"] if "vocal_description" in keys else "",
                duration=row["duration"] or 180,
                language=row["language"] or "English",
                key=row["key"] if "key" in keys else "",
                time_signature=row["time_signature"] if "time_signature" in keys else "4/4",
                instrumental=bool(row["instrumental"]) if "instrumental" in keys else False,
                inference_steps=row["inference_steps"] if "inference_steps" in keys else 20,
                guidance_scale=row["guidance_scale"] if "guidance_scale" in keys else 15.0,
                negative_prompt=row["negative_prompt"] if "negative_prompt" in keys else "",
                solver=row["solver"] if "solver" in keys else "heun",
                bitrate=row["bitrate"] if "bitrate" in keys else "320k",
                lora_name=row["lora_name"] if "lora_name" in keys else "",
                lora_strength=row["lora_strength"] if "lora_strength" in keys else 1.0,
            ),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    # --- Music History ---

    async def save_music_generation(self, config: "MusicConfig",
                                     scheduled_for: str | None = None) -> "MusicGeneration":
        from stack.models import MusicGeneration
        gen_id = str(uuid.uuid4())[:8]
        now = datetime.now(timezone.utc).isoformat()
        status = "scheduled" if scheduled_for else "pending"
        await self._conn.execute(
            """INSERT INTO music_history
               (id, title, lyrics, caption, genre, sub_style, tempo, mood,
                instrumentation, vocal_description, duration, language,
                key, time_signature, instrumental,
                inference_steps, guidance_scale, negative_prompt,
                solver, bitrate, lora_name, lora_strength,
                status, created_at, starred, tags, scheduled_for)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, 0, '[]', ?)""",
            (gen_id, config.title, config.lyrics, config.caption,
             config.genre, config.sub_style, config.tempo, config.mood,
             config.instrumentation, config.vocal_description,
             config.duration, config.language,
             config.key, config.time_signature, int(config.instrumental),
             config.inference_steps, config.guidance_scale, config.negative_prompt,
             config.solver, config.bitrate,
             config.lora_name, config.lora_strength,
             status, now, scheduled_for),
        )
        await self._conn.commit()
        return MusicGeneration(id=gen_id, config=config, created_at=now,
                               status=status, scheduled_for=scheduled_for)

    async def get_music_generation(self, gen_id: str) -> "MusicGeneration | None":
        cursor = await self._conn.execute(
            "SELECT * FROM music_history WHERE id = ?", (gen_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_music_generation(row) if row else None

    async def update_music_generation_status(self, gen_id: str, status: str,
                                              audio_path: str | None = None,
                                              scheduled_for: str | None = ...):
        """Update a music generation's status.

        Args:
            gen_id: Generation ID
            status: New status string
            audio_path: Optional audio file path
            scheduled_for: Pass a string to set, None to clear, or ... (default) to leave unchanged.
        """
        updates = ["status = ?"]
        params: list = [status]
        if audio_path is not None:
            updates.append("audio_path = ?")
            params.append(audio_path)
        if scheduled_for is not ...:
            updates.append("scheduled_for = ?")
            params.append(scheduled_for)
        params.append(gen_id)
        try:
            await self._conn.execute(
                f"UPDATE music_history SET {', '.join(updates)} WHERE id = ?",
                params,
            )
            await self._conn.commit()
        except Exception:
            await self._conn.rollback()
            raise

    async def get_scheduled_music_generations(self) -> list["MusicGeneration"]:
        """Return all generations with status='scheduled'."""
        cursor = await self._conn.execute(
            "SELECT * FROM music_history WHERE status = 'scheduled' ORDER BY scheduled_for",
        )
        rows = await cursor.fetchall()
        return [self._row_to_music_generation(r) for r in rows]

    async def list_music_generations(
        self,
        starred_only: bool = False,
        limit: int = 50,
        offset: int = 0,
        search: str | None = None,
        genre: str | None = None,
        tags: list[str] | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list["MusicGeneration"]:
        """List music generations with optional SQL-level filtering."""
        base = "SELECT * FROM music_history"
        conditions = []
        params = []

        if starred_only:
            conditions.append("starred = 1")

        if search:
            conditions.append("(title LIKE ? OR genre LIKE ? OR lyrics LIKE ? OR caption LIKE ?)")
            term = f"%{search}%"
            params.extend([term, term, term, term])

        if genre:
            conditions.append("genre LIKE ?")
            params.append(f"%{genre}%")

        if tags:
            for tag in tags:
                conditions.append("tags LIKE ?")
                params.append(f'%"{tag}"%')

        if date_from:
            conditions.append("created_at >= ?")
            params.append(date_from)

        if date_to:
            conditions.append("created_at <= ?")
            params.append(f"{date_to}T23:59:59")

        where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
        q = f"{base}{where} ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        cursor = await self._conn.execute(q, params)
        rows = await cursor.fetchall()
        return [self._row_to_music_generation(r) for r in rows]

    async def delete_music_generation(self, gen_id: str):
        await self._conn.execute("DELETE FROM music_history WHERE id = ?", (gen_id,))
        await self._conn.commit()

    async def update_music_generation(self, gen_id: str, starred: bool | None = None, tags: list[str] | None = None):
        updates = []
        params = []
        if starred is not None:
            updates.append("starred = ?")
            params.append(int(starred))
        if tags is not None:
            updates.append("tags = ?")
            params.append(json.dumps(tags))
        if updates:
            params.append(gen_id)
            try:
                await self._conn.execute(
                    f"UPDATE music_history SET {', '.join(updates)} WHERE id = ?",
                    params,
                )
                await self._conn.commit()
            except Exception:
                await self._conn.rollback()
                raise

    @staticmethod
    def _row_to_music_generation(row) -> "MusicGeneration":
        from stack.models import MusicGeneration, MusicConfig
        keys = row.keys()
        return MusicGeneration(
            id=row["id"],
            config=MusicConfig(
                title=row["title"] or "",
                lyrics=row["lyrics"] or "",
                caption=row["caption"] if "caption" in keys else "",
                genre=row["genre"] or "",
                sub_style=row["sub_style"] or "",
                tempo=row["tempo"] or "120",
                mood=row["mood"] or "",
                instrumentation=row["instrumentation"] or "",
                vocal_description=row["vocal_description"] if "vocal_description" in keys else "",
                duration=row["duration"] or 180,
                language=row["language"] or "English",
                key=row["key"] if "key" in keys else "",
                time_signature=row["time_signature"] if "time_signature" in keys else "4/4",
                instrumental=bool(row["instrumental"]) if "instrumental" in keys else False,
                inference_steps=row["inference_steps"] if "inference_steps" in keys else 20,
                guidance_scale=row["guidance_scale"] if "guidance_scale" in keys else 15.0,
                negative_prompt=row["negative_prompt"] if "negative_prompt" in keys else "",
                solver=row["solver"] if "solver" in keys else "heun",
                bitrate=row["bitrate"] if "bitrate" in keys else "320k",
                lora_name=row["lora_name"] if "lora_name" in keys else "",
                lora_strength=row["lora_strength"] if "lora_strength" in keys else 1.0,
            ),
            audio_path=row["audio_path"],
            status=row["status"],
            created_at=row["created_at"],
            starred=bool(row["starred"]),
            tags=json.loads(row["tags"]) if row["tags"] else [],
            scheduled_for=row["scheduled_for"] if "scheduled_for" in keys else None,
        )

    # --- Image Presets ---

    async def save_image_preset(self, name: str, config: "ImageConfig") -> "ImagePreset":
        from stack.models import ImagePreset
        preset_id = str(uuid.uuid4())[:8]
        now = datetime.now(timezone.utc).isoformat()
        await self._conn.execute(
            """INSERT INTO image_presets
               (id, name, config, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?)""",
            (preset_id, name, json.dumps(config.model_dump()), now, now),
        )
        await self._conn.commit()
        return ImagePreset(id=preset_id, name=name, config=config, created_at=now, updated_at=now)

    async def list_image_presets(self, limit: int = 50, offset: int = 0) -> list["ImagePreset"]:
        cursor = await self._conn.execute("SELECT * FROM image_presets ORDER BY name LIMIT ? OFFSET ?", (limit, offset))
        rows = await cursor.fetchall()
        return [self._row_to_image_preset(r) for r in rows]

    async def get_image_preset(self, preset_id: str) -> "ImagePreset | None":
        cursor = await self._conn.execute(
            "SELECT * FROM image_presets WHERE id = ?", (preset_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_image_preset(row) if row else None

    async def update_image_preset(self, preset_id: str, name: str | None = None,
                                   config: "ImageConfig | None" = None) -> "ImagePreset | None":
        now = datetime.now(timezone.utc).isoformat()
        try:
            if name is not None:
                await self._conn.execute(
                    "UPDATE image_presets SET name = ?, updated_at = ? WHERE id = ?",
                    (name, now, preset_id),
                )
            if config is not None:
                await self._conn.execute(
                    "UPDATE image_presets SET config = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(config.model_dump()), now, preset_id),
                )
            await self._conn.commit()
        except Exception:
            await self._conn.rollback()
            raise
        return await self.get_image_preset(preset_id)

    async def delete_image_preset(self, preset_id: str) -> bool:
        cursor = await self._conn.execute(
            "DELETE FROM image_presets WHERE id = ?", (preset_id,)
        )
        await self._conn.commit()
        return cursor.rowcount > 0

    @staticmethod
    def _row_to_image_preset(row) -> "ImagePreset":
        from stack.models import ImagePreset, ImageConfig
        config_data = json.loads(row["config"]) if row["config"] else {}
        return ImagePreset(
            id=row["id"],
            name=row["name"],
            config=ImageConfig(**config_data),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    # --- Image History ---

    async def save_image_generation(self, config: "ImageConfig",
                                     gen_id: str | None = None,
                                     scheduled_for: str | None = None) -> "ImageGeneration":
        from stack.models import ImageGeneration
        if gen_id is None:
            gen_id = str(uuid.uuid4())[:8]
        now = datetime.now(timezone.utc).isoformat()
        status = "scheduled" if scheduled_for else "pending"
        await self._conn.execute(
            """INSERT INTO image_history
               (id, prompt, negative_prompt, width, height,
                num_inference_steps, guidance_scale, seed, num_images,
                lora_name, lora_strength, output_format, scheduler,
                image_paths, status, created_at, starred, tags,
                generation_time_seconds, scheduled_for)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '[]', 0, ?)""",
            (gen_id, config.prompt, config.negative_prompt,
             config.width, config.height,
             config.num_inference_steps, config.guidance_scale,
             config.seed, config.num_images,
             config.lora_name, config.lora_strength,
             config.output_format, config.scheduler,
             json.dumps([]), status, now, scheduled_for),
        )
        await self._conn.commit()
        return ImageGeneration(id=gen_id, config=config, created_at=now,
                               status=status, scheduled_for=scheduled_for)

    async def get_image_generation(self, gen_id: str) -> "ImageGeneration | None":
        cursor = await self._conn.execute(
            "SELECT * FROM image_history WHERE id = ?", (gen_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_image_generation(row) if row else None

    async def update_image_generation_status(self, gen_id: str, status: str,
                                              image_paths: list[str] | None = None,
                                              scheduled_for: str | None = ...):
        """Update an image generation's status.

        Args:
            gen_id: Generation ID
            status: New status string
            image_paths: Optional list of image file paths
            scheduled_for: Pass a string to set, None to clear, or ... (default) to leave unchanged.
        """
        updates = ["status = ?"]
        params: list = [status]
        if image_paths is not None:
            updates.append("image_paths = ?")
            params.append(json.dumps(image_paths))
        if scheduled_for is not ...:
            updates.append("scheduled_for = ?")
            params.append(scheduled_for)
        params.append(gen_id)
        try:
            await self._conn.execute(
                f"UPDATE image_history SET {', '.join(updates)} WHERE id = ?",
                params,
            )
            await self._conn.commit()
        except Exception:
            await self._conn.rollback()
            raise

    async def get_scheduled_image_generations(self) -> list["ImageGeneration"]:
        """Return all image generations with status='scheduled'."""
        cursor = await self._conn.execute(
            "SELECT * FROM image_history WHERE status = 'scheduled' ORDER BY scheduled_for",
        )
        rows = await cursor.fetchall()
        return [self._row_to_image_generation(r) for r in rows]

    async def list_image_generations(
        self,
        starred_only: bool = False,
        limit: int = 50,
        offset: int = 0,
        search: str | None = None,
        width: int | None = None,
        height: int | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        status: str | None = None,
    ) -> list["ImageGeneration"]:
        """List image generations with optional SQL-level filtering."""
        base = "SELECT * FROM image_history"
        conditions = []
        params = []

        if starred_only:
            conditions.append("starred = 1")

        if search:
            conditions.append("(prompt LIKE ? OR negative_prompt LIKE ?)")
            term = f"%{search}%"
            params.extend([term, term])

        if width is not None:
            conditions.append("width = ?")
            params.append(width)

        if height is not None:
            conditions.append("height = ?")
            params.append(height)

        if date_from:
            conditions.append("created_at >= ?")
            params.append(date_from)

        if date_to:
            conditions.append("created_at <= ?")
            params.append(f"{date_to}T23:59:59")

        if status:
            conditions.append("status = ?")
            params.append(status)

        where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
        q = f"{base}{where} ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        cursor = await self._conn.execute(q, params)
        rows = await cursor.fetchall()
        return [self._row_to_image_generation(r) for r in rows]

    async def delete_image_generation(self, gen_id: str):
        await self._conn.execute("DELETE FROM image_history WHERE id = ?", (gen_id,))
        await self._conn.commit()

    async def update_image_generation(self, gen_id: str, starred: bool | None = None, tags: list[str] | None = None):
        updates = []
        params = []
        if starred is not None:
            updates.append("starred = ?")
            params.append(int(starred))
        if tags is not None:
            updates.append("tags = ?")
            params.append(json.dumps(tags))
        if updates:
            params.append(gen_id)
            try:
                await self._conn.execute(
                    f"UPDATE image_history SET {', '.join(updates)} WHERE id = ?",
                    params,
                )
                await self._conn.commit()
            except Exception:
                await self._conn.rollback()
                raise

    @staticmethod
    def _row_to_image_generation(row) -> "ImageGeneration":
        from stack.models import ImageGeneration, ImageConfig
        keys = row.keys()
        return ImageGeneration(
            id=row["id"],
            config=ImageConfig(
                prompt=row["prompt"],
                negative_prompt=row["negative_prompt"] or "",
                width=row["width"] if "width" in keys else 1024,
                height=row["height"] if "height" in keys else 1024,
                num_inference_steps=row["num_inference_steps"] if "num_inference_steps" in keys else 28,
                guidance_scale=row["guidance_scale"] if "guidance_scale" in keys else 3.5,
                seed=row["seed"],
                num_images=row["num_images"] if "num_images" in keys else 1,
                lora_name=row["lora_name"] if "lora_name" in keys else "",
                lora_strength=row["lora_strength"] if "lora_strength" in keys else 1.0,
                output_format=row["output_format"] if "output_format" in keys else "png",
                scheduler=row["scheduler"] if "scheduler" in keys else "",
            ),
            image_paths=json.loads(row["image_paths"]) if row["image_paths"] else [],
            status=row["status"],
            created_at=row["created_at"],
            starred=bool(row["starred"]),
            tags=json.loads(row["tags"]) if row["tags"] else [],
            generation_time_seconds=row["generation_time_seconds"] if "generation_time_seconds" in keys else 0,
            scheduled_for=row["scheduled_for"] if "scheduled_for" in keys else None,
        )

    # --- Activity Log ---

    async def log_activity(
        self,
        activity_type: str,
        title: str,
        description: str | None = None,
        service_id: str | None = None,
        status: str = "info",
        metadata: dict | None = None,
    ):
        activity_id = str(uuid.uuid4())[:8]
        now = datetime.now(timezone.utc).isoformat()
        await self._conn.execute(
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
                json.dumps(metadata) if metadata else None,
            ),
        )
        await self._conn.commit()

    async def get_activities(
        self,
        limit: int = 50,
        offset: int = 0,
        activity_type: str | None = None,
    ) -> list[dict]:
        if activity_type:
            cursor = await self._conn.execute(
                "SELECT * FROM activity_log WHERE type = ? ORDER BY timestamp DESC LIMIT ? OFFSET ?",
                (activity_type, limit, offset),
            )
        else:
            cursor = await self._conn.execute(
                "SELECT * FROM activity_log ORDER BY timestamp DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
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
                "metadata": json.loads(row["metadata"]) if row["metadata"] else None,
            }
            for row in rows
        ]

    async def cleanup_old_activities(self, max_age_days: int = 30):
        from datetime import timedelta
        cutoff = (datetime.now(timezone.utc) - timedelta(days=max_age_days)).isoformat()
        await self._conn.execute(
            "DELETE FROM activity_log WHERE timestamp < ?", (cutoff,)
        )
        await self._conn.commit()

    # --- Templates ---

    async def create_template(self, name: str, category: str, config: str,
                              description: str = "") -> dict:
        template_id = str(uuid.uuid4())[:8]
        now = datetime.now(timezone.utc).isoformat()
        await self._conn.execute(
            """INSERT INTO templates (id, name, category, description, config,
               created_at, updated_at, usage_count, pinned)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0)""",
            (template_id, name, category, description, config, now, now),
        )
        await self._conn.commit()
        return {
            "id": template_id, "name": name, "category": category,
            "description": description, "config": config,
            "created_at": now, "updated_at": now,
            "usage_count": 0, "pinned": False,
        }

    async def get_templates(self, category: str | None = None, limit: int = 50, offset: int = 0) -> list[dict]:
        if category:
            cursor = await self._conn.execute(
                "SELECT * FROM templates WHERE category = ? ORDER BY pinned DESC, usage_count DESC, name LIMIT ? OFFSET ?",
                (category, limit, offset),
            )
        else:
            cursor = await self._conn.execute(
                "SELECT * FROM templates ORDER BY pinned DESC, usage_count DESC, name LIMIT ? OFFSET ?",
                (limit, offset),
            )
        rows = await cursor.fetchall()
        return [self._row_to_template(r) for r in rows]

    async def get_template(self, template_id: str) -> dict | None:
        cursor = await self._conn.execute(
            "SELECT * FROM templates WHERE id = ?", (template_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_template(row) if row else None

    async def update_template(self, template_id: str, name: str | None = None,
                               category: str | None = None,
                               description: str | None = None,
                               config: str | None = None) -> dict | None:
        now = datetime.now(timezone.utc).isoformat()
        updates = ["updated_at = ?"]
        params = [now]
        if name is not None:
            updates.append("name = ?")
            params.append(name)
        if category is not None:
            updates.append("category = ?")
            params.append(category)
        if description is not None:
            updates.append("description = ?")
            params.append(description)
        if config is not None:
            updates.append("config = ?")
            params.append(config)
        params.append(template_id)
        try:
            await self._conn.execute(
                f"UPDATE templates SET {', '.join(updates)} WHERE id = ?", params
            )
            await self._conn.commit()
        except Exception:
            await self._conn.rollback()
            raise
        return await self.get_template(template_id)

    async def delete_template(self, template_id: str):
        await self._conn.execute(
            "DELETE FROM templates WHERE id = ?", (template_id,)
        )
        await self._conn.commit()

    async def increment_template_usage(self, template_id: str):
        await self._conn.execute(
            "UPDATE templates SET usage_count = usage_count + 1, updated_at = ? WHERE id = ?",
            (datetime.now(timezone.utc).isoformat(), template_id),
        )
        await self._conn.commit()
        return await self.get_template(template_id)

    async def toggle_template_pin(self, template_id: str) -> dict | None:
        await self._conn.execute(
            "UPDATE templates SET pinned = CASE WHEN pinned = 1 THEN 0 ELSE 1 END, updated_at = ? WHERE id = ?",
            (datetime.now(timezone.utc).isoformat(), template_id),
        )
        await self._conn.commit()
        return await self.get_template(template_id)

    @staticmethod
    def _row_to_template(row) -> dict:
        return {
            "id": row["id"],
            "name": row["name"],
            "category": row["category"],
            "description": row["description"] or "",
            "config": row["config"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "usage_count": row["usage_count"],
            "pinned": bool(row["pinned"]),
        }

    # --- Conversations ---

    async def create_conversation(self, conversation_id: str, title: str,
                                  category: str = "chat"):
        now = datetime.now(timezone.utc).isoformat()
        await self._conn.execute(
            """INSERT INTO conversations (id, title, category, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?)""",
            (conversation_id, title, category, now, now),
        )
        await self._conn.commit()
        return {
            "id": conversation_id, "title": title, "category": category,
            "created_at": now, "updated_at": now, "messages": [],
        }

    async def list_conversations(self, category: str | None = None, limit: int = 50, offset: int = 0) -> list[dict]:
        if category:
            cursor = await self._conn.execute(
                "SELECT * FROM conversations WHERE category = ? ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                (category, limit, offset),
            )
        else:
            cursor = await self._conn.execute(
                "SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
        rows = await cursor.fetchall()
        return [
            {
                "id": r["id"], "title": r["title"], "category": r["category"],
                "created_at": r["created_at"], "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    async def get_conversation(self, conversation_id: str) -> dict | None:
        cursor = await self._conn.execute(
            "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
        )
        row = await cursor.fetchone()
        if not row:
            return None
        msg_cursor = await self._conn.execute(
            "SELECT * FROM conversation_messages WHERE conversation_id = ? ORDER BY id",
            (conversation_id,),
        )
        msg_rows = await msg_cursor.fetchall()
        messages = [
            {
                "id": m["id"], "role": m["role"], "content": m["content"],
                "reasoning": m["reasoning"], "audio_url": m["audio_url"],
                "created_at": m["created_at"],
            }
            for m in msg_rows
        ]
        return {
            "id": row["id"], "title": row["title"], "category": row["category"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
            "messages": messages,
        }

    async def save_message(self, conversation_id: str, role: str, content: str,
                           reasoning: str | None = None,
                           audio_url: str | None = None) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        try:
            cursor = await self._conn.execute(
                """INSERT INTO conversation_messages
                   (conversation_id, role, content, reasoning, audio_url, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (conversation_id, role, content, reasoning, audio_url, now),
            )
            await self._conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
            await self._conn.commit()
        except Exception:
            await self._conn.rollback()
            raise
        return {
            "id": cursor.lastrowid, "conversation_id": conversation_id,
            "role": role, "content": content, "reasoning": reasoning,
            "audio_url": audio_url, "created_at": now,
        }

    async def delete_conversation(self, conversation_id: str):
        try:
            await self._conn.execute(
                "DELETE FROM conversation_messages WHERE conversation_id = ?",
                (conversation_id,),
            )
            await self._conn.execute(
                "DELETE FROM conversations WHERE id = ?", (conversation_id,)
            )
            await self._conn.commit()
        except Exception:
            await self._conn.rollback()
            raise
