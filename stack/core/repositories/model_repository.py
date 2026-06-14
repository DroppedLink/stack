# stack/core/repositories/model_repository.py
from __future__ import annotations

from stack.models import ModelInfo, ModelStatus, ModelType, Backend
from stack.core.repositories.base import BaseRepository, QueryBuilder


class ModelRepository(BaseRepository):
    """Repository for model registry operations."""

    async def upsert(self, model: ModelInfo) -> None:
        """Insert or update a model record."""
        await self._execute(
            """INSERT OR REPLACE INTO models
               (id, name, type, path, backend, size_disk, estimated_vram,
                quantization, parameters, status, endpoint, priority, capabilities)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                model.id, model.name, model.type.value, model.path,
                model.backend.value, model.size_disk, model.estimated_vram,
                model.quantization, model.parameters, model.status.value,
                model.endpoint, model.priority, self._json_dumps(model.capabilities),
            ),
        )
        await self._commit()

    async def get(self, model_id: str) -> ModelInfo | None:
        """Get a single model by ID."""
        cursor = await self._execute(
            "SELECT * FROM models WHERE id = ?",
            (model_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_model(row) if row else None

    async def list(self, limit: int = 200, offset: int = 0,
                  status: ModelStatus | None = None,
                  model_type: ModelType | None = None) -> list[ModelInfo]:
        """List models with optional filtering."""
        builder = QueryBuilder("SELECT * FROM models")

        if status is not None:
            builder.where_eq("status", status.value)
        if model_type is not None:
            builder.where_eq("type", model_type.value)

        builder.order("name").paginate(limit, offset)
        query, params = builder.build()

        cursor = await self._execute(query, params)
        rows = await cursor.fetchall()
        return [self._row_to_model(row) for row in rows]

    async def delete(self, model_id: str) -> bool:
        """Delete a model by ID. Returns True if deleted."""
        cursor = await self._execute(
            "DELETE FROM models WHERE id = ?",
            (model_id,)
        )
        await self._commit()
        return cursor.rowcount > 0

    async def update_status(self, model_id: str, status: ModelStatus,
                          endpoint: str = "") -> None:
        """Update model status and endpoint."""
        await self._execute(
            "UPDATE models SET status = ?, endpoint = ? WHERE id = ?",
            (status.value, endpoint, model_id),
        )
        await self._commit()

    async def find_by_status(self, status: ModelStatus) -> list[ModelInfo]:
        """Find all models with a specific status."""
        builder = QueryBuilder("SELECT * FROM models")
        builder.where_eq("status", status.value)
        query, params = builder.build()

        cursor = await self._execute(query, params)
        rows = await cursor.fetchall()
        return [self._row_to_model(row) for row in rows]

    async def count(self, status: ModelStatus | None = None) -> int:
        """Count models, optionally filtered by status."""
        if status is not None:
            cursor = await self._execute(
                "SELECT COUNT(*) FROM models WHERE status = ?",
                (status.value,)
            )
        else:
            cursor = await self._execute("SELECT COUNT(*) FROM models")

        row = await cursor.fetchone()
        return row[0] if row else 0

    def _row_to_model(self, row) -> ModelInfo:
        """Convert database row to ModelInfo."""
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
            capabilities=self._json_loads(row["capabilities"]),
        )
