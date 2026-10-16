"""ASGI request middleware: request-id correlation + structured access logs.

Implemented as a pure ASGI middleware (not ``BaseHTTPMiddleware``) so it does not
buffer response bodies — important for the SSE streaming tutor endpoint.
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Awaitable, Callable

from app.core.logging import request_id_var

access_logger = logging.getLogger("asset.access")

_HEADER = b"x-request-id"


class RequestContextMiddleware:
    """Assign/propagate ``X-Request-ID`` and log one line per request."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(
        self,
        scope: dict[str, Any],
        receive: Callable[[], Awaitable[dict[str, Any]]],
        send: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        incoming = {k.lower(): v for k, v in scope.get("headers", [])}
        raw_rid = incoming.get(_HEADER, b"")
        request_id = raw_rid.decode("latin-1").strip() if raw_rid else uuid.uuid4().hex
        token = request_id_var.set(request_id)

        start = time.perf_counter()
        status_code = {"value": 500}

        async def send_wrapper(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                status_code["value"] = message["status"]
                headers = list(message.get("headers", []))
                if not any(k.lower() == _HEADER for k, _ in headers):
                    headers.append((_HEADER, request_id.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            access_logger.info(
                "%s %s -> %s",
                scope.get("method", "-"),
                scope.get("path", "-"),
                status_code["value"],
                extra={
                    "method": scope.get("method"),
                    "path": scope.get("path"),
                    "status": status_code["value"],
                    "duration_ms": duration_ms,
                    "client": (scope.get("client") or [None])[0],
                },
            )
            request_id_var.reset(token)
