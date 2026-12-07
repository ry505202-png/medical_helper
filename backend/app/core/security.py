"""Security middleware, request size caps, CORS, and API rate limiting."""

from collections.abc import Callable
from typing import cast

from fastapi import Request
from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class _PayloadTooLargeError(Exception):
    """Internal signal raised when streaming request body exceeds max_bytes."""


class RequestSizeLimitMiddleware:
    """ASGI middleware enforcing a strict upper bound on HTTP request body size."""

    def __init__(self, app: ASGIApp, max_bytes: int = 65536) -> None:
        """Initialize the middleware with maximum permitted payload bytes."""
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Reject oversized requests via Content-Length or streaming chunk count."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        raw_len = headers.get(b"content-length")
        if raw_len is not None:
            try:
                content_length = int(raw_len.decode("ascii"))
            except ValueError:
                resp = JSONResponse({"detail": "Invalid Content-Length header."}, status_code=400)
                await resp(scope, receive, send)
                return
            if content_length > self.max_bytes:
                resp = JSONResponse(
                    {"detail": "Request payload exceeds maximum allowed size."},
                    status_code=413,
                )
                await resp(scope, receive, send)
                return

        bytes_seen = 0

        async def limited_receive() -> Message:
            nonlocal bytes_seen
            message = await receive()
            if message["type"] == "http.request":
                body = message.get("body", b"")
                bytes_seen += len(body)
                if bytes_seen > self.max_bytes:
                    raise _PayloadTooLargeError()
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _PayloadTooLargeError:
            resp = JSONResponse(
                {"detail": "Request payload exceeds maximum allowed size."},
                status_code=413,
            )
            await resp(scope, receive, send)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach standard HTTP security headers to every API response."""

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        """Inject defensive HTTP response headers (CSP, HSTS, nosniff, frame deny)."""
        _ = request
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


def create_limiter(default_limit: str) -> Limiter:
    """Create a slowapi rate limiter configured with the given default rule."""
    return Limiter(key_func=get_remote_address, default_limits=[default_limit])


def enforce_rate_limit(request: Request) -> None:
    """Enforce configured slowapi rate limits for the matched route endpoint."""
    limiter: Limiter = request.app.state.limiter
    if not limiter.enabled:
        return

    endpoint = cast(Callable[..., object] | None, request.scope.get("endpoint"))
    limiter._check_request_limit(request, endpoint, in_middleware=False)
