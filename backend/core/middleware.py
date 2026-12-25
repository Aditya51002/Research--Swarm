"""Plain ASGI middleware: request ids and body-size limits that act before any route code runs."""

from __future__ import annotations

import json
from uuid import uuid4

SLACK = 8 * 1024  # multipart framing around an upload
DEFAULT_LIMIT = 1024 * 1024
# path -> (byte limit, message); same {"detail": ...} shape as the route errors the frontend already reads
PATH_LIMITS = {
    "/api/image": (500 * 1024 + SLACK, "Image exceeds 500KB limit. Please compress before uploading."),
    "/api/voice": (24 * 1024 * 1024 + SLACK, "Audio file exceeds 24MB limit"),
}


class RequestIdMiddleware:
    """Give every request a fresh id, return it in X-Request-ID and expose it as scope state."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        request_id = uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id

        async def send_with_id(message) -> None:
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), (b"x-request-id", request_id.encode())]}
            await send(message)

        await self.app(scope, receive, send_with_id)


async def _reject(send, status: int, error: str) -> None:
    body = json.dumps({"detail": error}).encode()
    await send({"type": "http.response.start", "status": status, "headers": [
        (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"connection", b"close"),
    ]})
    await send({"type": "http.response.body", "body": body})


class BodyLimitMiddleware:
    """Refuse oversized bodies up front (Content-Length) and mid-stream (chunked, or a lying length)."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        limit, too_large = PATH_LIMITS.get(scope["path"], (DEFAULT_LIMIT, "Request body too large"))
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None:
            if not declared.isdigit():
                return await _reject(send, 400, "Invalid Content-Length")
            if int(declared) > limit:
                return await _reject(send, 413, too_large)

        seen, rejected = 0, False

        async def counted_receive():
            nonlocal seen, rejected
            if rejected:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    rejected = True
                    await _reject(send, 413, too_large)
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message) -> None:
            if not rejected:  # the app may still try to answer a request we already refused
                await send(message)

        await self.app(scope, counted_receive, guarded_send)
