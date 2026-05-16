"""Request-scoped context variables for tracing and structured logging."""

from contextvars import ContextVar

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
