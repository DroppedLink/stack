# stack/server/dependencies.py
"""FastAPI dependency injection functions.

This module provides dependency functions for use with FastAPI's Depends().
It replaces the global state pattern with explicit, testable dependencies.
"""

from __future__ import annotations

from functools import lru_cache
from typing import AsyncGenerator

from fastapi import Depends

from stack.config import StackConfig, load_config
from stack.core.arbiter import Arbiter
from stack.core.supervisor import Supervisor
from stack.core.registry import Registry
from stack.database import Database
from stack.core.repositories import (
    ModelRepository,
    GenerationRepository,
    PronunciationRepository,
    MusicPresetRepository,
    ImagePresetRepository,
    ConversationRepository,
)


# --- Singleton Core Dependencies (initialized at startup) ---

def _get_arbiter() -> Arbiter | None:
    """Get the global Arbiter instance (set during app startup)."""
    from stack.main import app
    return getattr(app.state, "arbiter", None)


def _get_supervisor() -> Supervisor | None:
    """Get the global Supervisor instance (set during app startup)."""
    from stack.main import app
    return getattr(app.state, "supervisor", None)


def _get_registry() -> Registry | None:
    """Get the global Registry instance (set during app startup)."""
    from stack.main import app
    return getattr(app.state, "registry", None)


def _get_db() -> Database | None:
    """Get the global Database instance (set during app startup)."""
    from stack.main import app
    return getattr(app.state, "db", None)


def _get_config() -> StackConfig | None:
    """Get the global Config instance (set during app startup)."""
    from stack.main import app
    return getattr(app.state, "config", None)


# --- FastAPI Dependency Functions ---

async def get_db() -> Database:
    """Dependency to get the Database instance."""
    db = _get_db()
    if db is None:
        raise RuntimeError("Database not initialized. Check app startup.")
    return db


async def get_arbiter() -> Arbiter:
    """Dependency to get the Arbiter instance."""
    arbiter = _get_arbiter()
    if arbiter is None:
        raise RuntimeError("Arbiter not initialized. Check app startup.")
    return arbiter


async def get_supervisor() -> Supervisor:
    """Dependency to get the Supervisor instance."""
    supervisor = _get_supervisor()
    if supervisor is None:
        raise RuntimeError("Supervisor not initialized. Check app startup.")
    return supervisor


async def get_registry() -> Registry:
    """Dependency to get the Registry instance."""
    registry = _get_registry()
    if registry is None:
        raise RuntimeError("Registry not initialized. Check app startup.")
    return registry


async def get_config() -> StackConfig:
    """Dependency to get the Config instance."""
    config = _get_config()
    if config is None:
        raise RuntimeError("Config not initialized. Check app startup.")
    return config


# --- Repository Dependencies ---
#
# These are `yield`-based dependencies: FastAPI runs the code after `yield`
# when the request finishes, guaranteeing the per-request connection is closed.
# Returning the repo directly (without yield) would leak a SQLite connection
# and a thread-pool slot on every request.

async def get_model_repository(
    db: Database = Depends(get_db),
) -> AsyncGenerator[ModelRepository, None]:
    """Dependency to get a ModelRepository instance."""
    repo = ModelRepository(db.db_path)
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


async def get_generation_repository(
    db: Database = Depends(get_db),
) -> AsyncGenerator[GenerationRepository, None]:
    """Dependency to get a GenerationRepository instance."""
    repo = GenerationRepository(db.db_path)
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


async def get_pronunciation_repository(
    db: Database = Depends(get_db),
) -> AsyncGenerator[PronunciationRepository, None]:
    """Dependency to get a PronunciationRepository instance."""
    repo = PronunciationRepository(db.db_path)
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


async def get_music_preset_repository(
    db: Database = Depends(get_db),
) -> AsyncGenerator[MusicPresetRepository, None]:
    """Dependency to get a MusicPresetRepository instance."""
    repo = MusicPresetRepository(db.db_path)
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


async def get_image_preset_repository(
    db: Database = Depends(get_db),
) -> AsyncGenerator[ImagePresetRepository, None]:
    """Dependency to get an ImagePresetRepository instance."""
    repo = ImagePresetRepository(db.db_path)
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


async def get_conversation_repository(
    db: Database = Depends(get_db),
) -> AsyncGenerator[ConversationRepository, None]:
    """Dependency to get a ConversationRepository instance."""
    repo = ConversationRepository(db.db_path)
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


# --- Cached Config Dependency ---

@lru_cache()
def get_cached_config() -> StackConfig:
    """Cached config dependency (for endpoints that don't need latest)."""
    return load_config()
