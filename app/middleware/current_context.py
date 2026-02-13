"""
DHH's CurrentAttributes pattern — thread-isolated request context.
Makes Current.user and Current.org available everywhere without parameter passing.

Uses raw ASGI middleware (not BaseHTTPMiddleware) to avoid
body-buffering issues that corrupt large multipart file uploads.
"""
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Optional
import uuid

from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send


@dataclass
class CurrentContext:
    """Thread-isolated request context."""
    user: Optional[dict] = None
    org: Optional[dict] = None
    request_id: Optional[str] = None


_current: ContextVar[CurrentContext] = ContextVar("current", default=CurrentContext())


class _CurrentMeta(type):
    """Metaclass that enables Current.user property access on the class itself."""

    @property
    def user(cls) -> Optional[dict]:
        return _current.get().user

    @property
    def org(cls) -> Optional[dict]:
        return _current.get().org

    @property
    def request_id(cls) -> Optional[str]:
        return _current.get().request_id


class Current(metaclass=_CurrentMeta):
    """
    Access request-scoped context from anywhere.

    Usage:
        Current.user        # dict or None
        Current.org         # dict or None
        Current.request_id  # str
        Current.set(user=u) # set values
        Current.reset()     # clear at request end
    """

    @classmethod
    def set(cls, **kwargs):
        ctx = _current.get()
        for key, value in kwargs.items():
            if hasattr(ctx, key):
                setattr(ctx, key, value)

    @classmethod
    def reset(cls):
        _current.set(CurrentContext())


class CurrentContextMiddleware:
    """Pure ASGI middleware — set Current context at request start, reset at end."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        Current.reset()
        Current.set(request_id=str(uuid.uuid4()))

        # Restore user/org from session
        request = Request(scope)
        if user := request.session.get("user"):
            Current.set(user=user)
        if org := request.session.get("org"):
            Current.set(org=org)

        try:
            await self.app(scope, receive, send)
        finally:
            Current.reset()
