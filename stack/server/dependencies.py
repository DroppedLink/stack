# stack/server/dependencies.py
"""FastAPI dependency injection functions.

This module provides dependency functions for use with FastAPI's Depends().
It replaces the global state pattern with explicit, testable dependencies.
"""

from __future__ import annotations

from functools import lru_cache

from stack.config import StackConfig, load_config
from stack.core.arbiter import Arbiter
from stack.core.supervisor import Supervisor
from stack.core.registry import Registry
from stack.database import Database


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


# --- Cached Config Dependency ---

@lru_cache()
def get_cached_config() -> StackConfig:
    """Cached config dependency (for endpoints that don't need latest)."""
    return load_config()
