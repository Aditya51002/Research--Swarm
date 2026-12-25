"""Authentication, ownership, and lightweight abuse controls."""

from __future__ import annotations

import asyncio
import hmac
from dataclasses import dataclass
from typing import Dict, Optional
from urllib.parse import urlparse
from uuid import UUID

from fastapi import Depends, HTTPException, Request, WebSocket, status

from config import demo_mode_enabled, settings
from core.auth import decode_access_token, is_revoked

SESSION_META_KEY = "session:{session_id}:meta"


def require_llm_provider(request: Request) -> None:
    """Refuse to start a run when no LLM key is set, unless demo mode is on."""

    router = request.app.state.llm_router
    if not demo_mode_enabled() and not (router.is_configured("groq") or router.is_configured("gemini")):
        raise HTTPException(status_code=503, detail="No LLM provider is configured")


@dataclass(frozen=True)
class AuthContext:
    """Identity attached to a request after JWT or API-key authentication."""

    user_id: str
    authenticated: bool
    claims: Optional[dict] = None  # JWT claims when the caller used a login token


def is_http_url(value: object) -> bool:
    """True only for absolute http(s) URLs; blocks javascript:, data: and the like before they become links."""

    if not isinstance(value, str):
        return False
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname)


def configured_api_keys() -> Dict[str, str]:
    """Parse RESEARCHSWARM_API_KEYS into {key: user_id}."""

    raw = settings.api_keys.get_secret_value().strip()
    if not raw:
        return {}

    parsed: Dict[str, str] = {}
    for index, item in enumerate(raw.split(","), start=1):
        item = item.strip()
        if not item:
            continue
        if ":" in item:
            user_id, key = item.split(":", 1)
            user_id = user_id.strip() or f"user-{index}"
            key = key.strip()
        else:
            user_id = "default"
            key = item
        if key:
            parsed[key] = user_id
    return parsed


def auth_enabled() -> bool:
    """Return True since authentication is always active."""

    return True


async def require_auth(request: Request) -> AuthContext:
    """Authenticate HTTP requests via JWT Bearer token or static API keys."""

    auth_header = request.headers.get("authorization")
    token = _extract_bearer(auth_header)

    if token:
        payload = decode_access_token(token)
        if payload and not await is_revoked(request.app.state.redis, payload):
            return AuthContext(user_id=payload["sub"], authenticated=True, claims=payload)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )

    keys = configured_api_keys()
    if keys:
        supplied = _extract_http_key(request)
        user_id = _match_key(supplied, keys)
        if user_id:
            return AuthContext(user_id=user_id, authenticated=True)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Valid API key required",
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
    )


async def authenticate_websocket(websocket: WebSocket) -> AuthContext:
    """Authenticate an accepted WebSocket. The token must arrive as the first message, never in the URL."""

    keys = configured_api_keys()
    if keys:  # service clients may send their key as a header
        user_id = _match_key(websocket.headers.get("x-api-key"), keys)
        if user_id:
            return AuthContext(user_id=user_id, authenticated=True)

    try:
        message = await asyncio.wait_for(websocket.receive_json(), settings.ws_auth_timeout_seconds)
        token = message.get("token") if message.get("type") == "auth" else None
        payload = decode_access_token(token) if isinstance(token, str) else None
        if payload and not await is_revoked(websocket.app.state.redis, payload):
            return AuthContext(user_id=payload["sub"], authenticated=True, claims=payload)
    except Exception:  # timeout, closed socket, not JSON, not an object: all mean "not authenticated"
        pass

    await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
    raise PermissionError("Authentication required")


async def ensure_session_access(
    request: Request, session_id: str, auth: AuthContext
) -> None:
    """Ensure the authenticated user owns the requested session."""

    meta = await request.app.state.redis.hgetall(
        SESSION_META_KEY.format(session_id=session_id)
    )
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")

    # Handle Redis returning bytes or strings
    owner_id = meta.get(b"owner_id", meta.get("owner_id"))
    if isinstance(owner_id, bytes):
        owner_id = owner_id.decode("utf-8")

    if owner_id != auth.user_id:
        raise HTTPException(status_code=404, detail="Session not found")


async def ensure_websocket_session_access(
    websocket: WebSocket, session_id: str, auth: AuthContext
) -> bool:
    """Return True if the WebSocket identity can read the session."""

    meta = await websocket.app.state.redis.hgetall(
        SESSION_META_KEY.format(session_id=session_id)
    )
    owner_id = meta.get(b"owner_id", meta.get("owner_id"))
    if isinstance(owner_id, bytes):
        owner_id = owner_id.decode("utf-8")

    if owner_id == auth.user_id:
        return True

    await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
    return False


async def enforce_rate_limit(request: Request, auth: AuthContext, name: str, limit: int, window: int) -> None:
    """Fixed-window limit per user (or per client address when unauthenticated)."""

    if limit <= 0 or window <= 0:
        return

    identity = auth.user_id if auth.authenticated else (request.client.host if request.client else "unknown")
    key = f"rate:{name}:{identity}"
    count = await request.app.state.redis.incr(key)
    if count == 1:
        await request.app.state.redis.expire(key, window)
    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests; try again shortly",
        )


async def enforce_session_rate_limit(request: Request, auth: AuthContext) -> None:
    """Apply a fixed-window rate limit for session creation."""

    await enforce_rate_limit(request, auth, "create_session", settings.session_rate_limit, settings.session_rate_window_seconds)


def rate_limited(name: str, limit_setting: str, window_setting: str):
    """Route dependency: limit one expensive endpoint per user, reading the settings at call time."""

    async def dependency(request: Request, auth: AuthContext = Depends(require_auth)) -> None:
        await enforce_rate_limit(request, auth, name, getattr(settings, limit_setting), getattr(settings, window_setting))

    return dependency


def _extract_http_key(request: Request) -> Optional[str]:
    return request.headers.get("x-api-key")


def _extract_bearer(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    prefix = "bearer "
    if value.lower().startswith(prefix):
        return value[len(prefix) :].strip()
    return None


def _match_key(supplied: Optional[str], keys: Dict[str, str]) -> Optional[str]:
    matched_user_id: Optional[str] = None
    for key, user_id in keys.items():
        supplied_value = supplied if supplied is not None else "\0" * len(key)
        if hmac.compare_digest(supplied_value, key):
            matched_user_id = user_id
    return matched_user_id


def normalize_session_id(session_id: str | UUID) -> str:
    """Return a canonical UUID session id or raise a 404-safe error."""

    try:
        return str(session_id if isinstance(session_id, UUID) else UUID(str(session_id)))
    except (TypeError, ValueError):
        raise HTTPException(status_code=404, detail="Session not found")
