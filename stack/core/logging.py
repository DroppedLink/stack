"""Structured logging formatter that includes request ID when available."""

import logging
from datetime import datetime, timezone

from stack.core.request_context import request_id


class StructuredFormatter(logging.Formatter):
    """Log formatter that includes timestamp, level, request_id, and message.

    Output format when request_id is set:
        2026-05-16 11:55:04 INFO [req=a1b2c3d4e5f6] Message here

    Output format when no request_id (e.g. startup):
        2026-05-16 11:55:04 INFO Message here
    """

    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.fromtimestamp(record.created, tz=timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        level = record.levelname
        req_id = request_id.get()
        message = record.getMessage()

        if req_id:
            return f"{ts} {level} [req={req_id}] {message}"
        return f"{ts} {level} {message}"


def setup_logging() -> None:
    """Apply the structured formatter to the root logger."""
    import os
    level_name = os.environ.get("STACK_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    root = logging.getLogger()
    handler = logging.StreamHandler()
    handler.setFormatter(StructuredFormatter())
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
