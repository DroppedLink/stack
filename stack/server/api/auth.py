import hmac
import logging

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


logger = logging.getLogger("stack.auth")

_bearer = HTTPBearer(auto_error=False)
_valid_keys: set[str] = set()


def init_auth(api_keys: list[str]):
    global _valid_keys
    _valid_keys = set(api_keys)
    if not _valid_keys:
        logger.warning(
            "=" * 72
            + "\nSECURITY WARNING: No API keys configured. The external APIs "
            "(/api/v1/voice/external, /api/v1/music/external, "
            "/api/v1/image/external) and the WebSocket endpoint are "
            "UNAUTHENTICATED and accept anonymous requests.\n"
            "Set STACK_API_KEYS (comma-separated) or 'api_keys' in config.yaml "
            "to require Bearer-token auth.\n"
            + "=" * 72
        )
    else:
        logger.info("API key auth enabled (%d key(s) configured).", len(_valid_keys))


def key_is_valid(candidate: str) -> bool:
    """Constant-time check that ``candidate`` matches a configured API key.

    Iterates ALL configured keys and OR-accumulates the result without
    short-circuiting, and uses hmac.compare_digest for each comparison so the
    check does not leak per-character or per-key timing. Returns False when no
    keys are configured.
    """
    # Compare on bytes: a non-ASCII candidate (e.g. a raw 0x80-0xFF byte in the
    # Authorization header, which Starlette decodes as latin-1) makes the str
    # form of compare_digest raise TypeError. Encoding first yields a clean
    # False so a malformed token returns 401, not 500.
    cand = candidate.encode("utf-8", "surrogatepass")
    matched = False
    for key in _valid_keys:
        if hmac.compare_digest(cand, key.encode("utf-8", "surrogatepass")):
            matched = True
    return matched


async def require_api_key(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    """Dependency that validates Bearer token for external API endpoints."""
    if not _valid_keys:
        return "anonymous"

    if not credentials:
        raise HTTPException(401, "Missing Authorization header. Use: Bearer <api_key>")

    if not key_is_valid(credentials.credentials):
        raise HTTPException(401, "Invalid API key")

    return credentials.credentials
