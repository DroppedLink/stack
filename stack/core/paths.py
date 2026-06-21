"""Filesystem path anchors and safe-path containment helpers.

Centralizes the project-root anchor and the containment checks used to
prevent path traversal when joining untrusted filename parts (manifest
``file`` fields, DB-stored ``audio_path`` / ``image_paths``) onto a base
directory before reading or serving a file.

This module lives in ``stack/core`` so it can be imported by both core and
server code without creating a server -> core import cycle.
"""

from pathlib import Path

# This file is <root>/stack/core/paths.py, so the project root (where
# config.yaml lives) is three parents up: core -> stack -> root.
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

VOICES_DIR = PROJECT_ROOT / "voices"
GENERATIONS_DIR = PROJECT_ROOT / "generations"


def safe_join(base: Path, *parts: str) -> Path:
    """Join untrusted ``parts`` onto ``base`` and assert the result stays inside.

    Returns the resolved absolute path. Raises ``ValueError`` if the result
    escapes ``base`` via ``..`` segments, an absolute component, or a symlink
    that points outside the base directory.
    """
    base_resolved = base.resolve()
    candidate = (base_resolved / Path(*parts)).resolve()
    if not candidate.is_relative_to(base_resolved):
        raise ValueError(f"Path escapes allowed directory: {candidate} not under {base_resolved}")
    return candidate


def assert_within(base: Path, candidate: Path) -> Path:
    """Assert an already-built ``candidate`` path resolves inside ``base``.

    Returns the resolved absolute path. Raises ``ValueError`` if it escapes.
    Use this for paths sourced from the database (which may be relative or
    absolute) before serving them to a client.
    """
    base_resolved = base.resolve()
    candidate_resolved = candidate.resolve()
    if not candidate_resolved.is_relative_to(base_resolved):
        raise ValueError(f"Path escapes allowed directory: {candidate_resolved} not under {base_resolved}")
    return candidate_resolved
