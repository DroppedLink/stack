from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


_bearer = HTTPBearer(auto_error=False)
_valid_keys: set[str] = set()


def init_auth(api_keys: list[str]):
    global _valid_keys
    _valid_keys = set(api_keys)


async def require_api_key(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    """Dependency that validates Bearer token for external API endpoints."""
    if not _valid_keys:
        return "anonymous"

    if not credentials:
        raise HTTPException(401, "Missing Authorization header. Use: Bearer <api_key>")

    if credentials.credentials not in _valid_keys:
        raise HTTPException(401, "Invalid API key")

    return credentials.credentials
