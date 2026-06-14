# stack/core/repositories/preset_repository.py
from __future__ import annotations

from stack.models import MusicPreset, MusicConfig, ImagePreset, ImageConfig
from stack.core.repositories.base import BaseRepository


class MusicPresetRepository(BaseRepository):
    """Repository for music generation presets."""

    async def save(self, name: str, config: MusicConfig) -> MusicPreset:
        """Save a new music preset."""
        preset_id = self._short_uuid()
        now = self._now_iso()

        await self._execute(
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
        await self._commit()
        return MusicPreset(id=preset_id, name=name, config=config,
                          created_at=now, updated_at=now)

    async def get(self, preset_id: str) -> MusicPreset | None:
        """Get a single music preset by ID."""
        cursor = await self._execute(
            "SELECT * FROM music_presets WHERE id = ?",
            (preset_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_music_preset(row) if row else None

    async def list(self, limit: int = 50, offset: int = 0) -> list[MusicPreset]:
        """List all music presets."""
        cursor = await self._execute(
            "SELECT * FROM music_presets ORDER BY name LIMIT ? OFFSET ?",
            (limit, offset)
        )
        rows = await cursor.fetchall()
        return [self._row_to_music_preset(r) for r in rows]

    async def update(self, preset_id: str, name: str | None = None,
                    config: MusicConfig | None = None) -> MusicPreset | None:
        """Update music preset name or config."""
        now = self._now_iso()

        if name is not None:
            await self._execute(
                "UPDATE music_presets SET name = ?, updated_at = ? WHERE id = ?",
                (name, now, preset_id),
            )

        if config is not None:
            await self._execute(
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

        await self._commit()
        return await self.get(preset_id)

    async def delete(self, preset_id: str) -> bool:
        """Delete a music preset."""
        cursor = await self._execute(
            "DELETE FROM music_presets WHERE id = ?",
            (preset_id,)
        )
        await self._commit()
        return cursor.rowcount > 0

    def _row_to_music_preset(self, row) -> MusicPreset:
        """Convert database row to MusicPreset."""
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


class ImagePresetRepository(BaseRepository):
    """Repository for image generation presets."""

    async def save(self, name: str, config: ImageConfig) -> ImagePreset:
        """Save a new image preset."""
        preset_id = self._short_uuid()
        now = self._now_iso()

        await self._execute(
            """INSERT INTO image_presets
               (id, name, config, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?)""",
            (preset_id, name, self._json_dumps(config.model_dump()), now, now),
        )
        await self._commit()
        return ImagePreset(id=preset_id, name=name, config=config,
                          created_at=now, updated_at=now)

    async def get(self, preset_id: str) -> ImagePreset | None:
        """Get a single image preset by ID."""
        cursor = await self._execute(
            "SELECT * FROM image_presets WHERE id = ?",
            (preset_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_image_preset(row) if row else None

    async def list(self, limit: int = 50, offset: int = 0) -> list[ImagePreset]:
        """List all image presets."""
        cursor = await self._execute(
            "SELECT * FROM image_presets ORDER BY name LIMIT ? OFFSET ?",
            (limit, offset)
        )
        rows = await cursor.fetchall()
        return [self._row_to_image_preset(r) for r in rows]

    async def update(self, preset_id: str, name: str | None = None,
                    config: ImageConfig | None = None) -> ImagePreset | None:
        """Update image preset name or config."""
        now = self._now_iso()

        if name is not None:
            await self._execute(
                "UPDATE image_presets SET name = ?, updated_at = ? WHERE id = ?",
                (name, now, preset_id),
            )

        if config is not None:
            await self._execute(
                "UPDATE image_presets SET config = ?, updated_at = ? WHERE id = ?",
                (self._json_dumps(config.model_dump()), now, preset_id),
            )

        await self._commit()
        return await self.get(preset_id)

    async def delete(self, preset_id: str) -> bool:
        """Delete an image preset."""
        cursor = await self._execute(
            "DELETE FROM image_presets WHERE id = ?",
            (preset_id,)
        )
        await self._commit()
        return cursor.rowcount > 0

    def _row_to_image_preset(self, row) -> ImagePreset:
        """Convert database row to ImagePreset."""
        config_data = self._json_loads(row["config"]) or {}
        return ImagePreset(
            id=row["id"],
            name=row["name"],
            config=ImageConfig(**config_data),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
