"""API key check for every endpoint except /health."""
import secrets
from typing import Optional

from fastapi import Header, HTTPException, Request


def require_api_key(request: Request, x_api_key: Optional[str] = Header(default=None)) -> None:
    """Allow the request only when the X-API-Key header matches the configured key.

    If no key is configured at all, every protected endpoint answers 503, so a server that
    was started without a key can never be used by accident.
    """
    expected = request.app.state.settings.api_key
    if not expected:
        raise HTTPException(status_code=503, detail="API_KEY is not configured on the server")
    # compare_digest takes the same time for every input, which prevents timing attacks.
    if not x_api_key or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="missing or invalid X-API-Key header")
