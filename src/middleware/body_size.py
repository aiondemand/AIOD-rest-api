"""
Rejects requests with a body larger than `[limits] max_request_bytes` with 413, before the body is
read into memory.

Without it, FastAPI reads a whole request body, however large, before any validation runs.
"""

import json
import uuid
from http import HTTPStatus

from config import LIMITS_CONFIG

DEFAULT_MAX_REQUEST_BYTES = 2 * 1024 * 1024
MAX_REQUEST_BYTES = int(LIMITS_CONFIG.get("max_request_bytes", DEFAULT_MAX_REQUEST_BYTES))


class _BodyTooLarge(Exception):
    """Stops reading a body that passed the limit."""


class BodySizeLimitMiddleware:
    """
    - A request that declares a larger Content-Length is rejected at once, unread.
    - A request without Content-Length (chunked) is counted while it is read. When it passes the
      limit, reading stops with an exception. The layers in between turn that exception into
      their own error response (e.g. FastAPI answers 400, and BaseHTTPMiddleware wraps the
      exception), so this middleware replaces whatever response follows with its 413.
    """

    def __init__(self, app, max_bytes: int = MAX_REQUEST_BYTES):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        content_length = _content_length(scope)
        if content_length is not None and content_length > self.max_bytes:
            await _send_too_large(send, self.max_bytes)
            return

        exchange = _LimitedExchange(receive, send, self.max_bytes)
        try:
            await self.app(scope, exchange.receive, exchange.send)
        except Exception:
            if not exchange.too_large:
                raise
        await exchange.reject_if_too_large()


class _LimitedExchange:
    """The receive and send of one request, counting the bytes received."""

    def __init__(self, receive, send, max_bytes: int):
        self._receive = receive
        self._send = send
        self.max_bytes = max_bytes
        self.received = 0
        self.too_large = False
        self.rejected = False

    async def receive(self):
        message = await self._receive()
        if message["type"] == "http.request":
            self.received += len(message.get("body", b""))
            if self.received > self.max_bytes:
                self.too_large = True
                raise _BodyTooLarge()
        return message

    async def send(self, message):
        if not self.too_large:
            await self._send(message)
        elif message["type"] == "http.response.start":
            await self.reject_if_too_large()
        # The app's own response to a body that is too large is dropped

    async def reject_if_too_large(self):
        if self.too_large and not self.rejected:
            self.rejected = True
            await _send_too_large(self._send, self.max_bytes)


async def _send_too_large(send, max_bytes: int) -> None:
    detail = f"Request body too large (max {max_bytes / (1024 * 1024):g} MB)."
    body = json.dumps({"detail": detail, "reference": uuid.uuid4().hex}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


def _content_length(scope) -> int | None:
    for name, value in scope.get("headers", []):
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None
