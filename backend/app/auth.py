import secrets
import logging
from typing import Optional
from fastapi import Request, WebSocket, status, Query
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from .config import Settings
from .errors import InvalidApiKeyError

logger = logging.getLogger("duck_bridge.auth")
security = HTTPBearer(auto_error=False)

def verify_api_key(request: Request, settings: Settings) -> None:
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        logger.warning("Request rejected: Missing Authorization header")
        raise InvalidApiKeyError("Missing Authorization header. Expected 'Authorization: Bearer <DUCK_BRIDGE_API_KEY>'.")

    parts = auth_header.strip().split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        logger.warning("Request rejected: Malformed Authorization header")
        raise InvalidApiKeyError("Invalid Authorization format. Expected 'Bearer <key>'.")

    provided_key = parts[1]
    expected_key = settings.duck_bridge_api_key

    if not expected_key or not secrets.compare_digest(provided_key, expected_key):
        logger.warning("Request rejected: Invalid API key provided")
        raise InvalidApiKeyError("Invalid API key.")

def verify_extension_token(token: Optional[str], settings: Settings) -> bool:
    if not token or not settings.extension_auth_secret:
        return False
    return secrets.compare_digest(token, settings.extension_auth_secret)
