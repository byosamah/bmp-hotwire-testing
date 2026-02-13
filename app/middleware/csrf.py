"""
CSRF protection middleware.
Generates token per session, validates on mutating requests.

Uses raw ASGI middleware (not BaseHTTPMiddleware) to avoid
body-buffering issues that corrupt large multipart file uploads.
"""
import secrets
from starlette.requests import Request
from starlette.responses import Response, JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class CSRFMiddleware:
    """Pure ASGI middleware — does not buffer the request body."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)

        # Ensure CSRF token exists in session
        if "csrf_token" not in request.session:
            request.session["csrf_token"] = secrets.token_hex(32)

        # Skip validation for safe methods
        if request.method in SAFE_METHODS:
            await self.app(scope, receive, send)
            return

        # Check header (HTMX sends it via hx-headers on <body>)
        session_token = request.session.get("csrf_token", "")
        request_token = request.headers.get("X-CSRF-Token", "")

        if request_token and request_token == session_token:
            # CSRF valid — pass through without touching the body
            await self.app(scope, receive, send)
            return

        # Header missing or invalid — reject
        if request.headers.get("HX-Request"):
            response = Response(
                content="<div class='alert alert-error'>Session expired. Please refresh.</div>",
                status_code=403,
                media_type="text/html",
            )
        else:
            response = JSONResponse({"error": "CSRF validation failed"}, status_code=403)

        await response(scope, receive, send)
