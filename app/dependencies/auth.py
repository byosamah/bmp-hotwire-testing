"""
Auth dependencies for FastAPI route protection.
"""
from fastapi import Request, HTTPException


async def get_current_user(request: Request) -> dict | None:
    """Get current user from session (returns None if not logged in)."""
    return request.session.get("user")


async def require_auth(request: Request) -> dict:
    """Dependency that requires authentication."""
    user = request.session.get("user")
    if not user:
        if request.headers.get("HX-Request"):
            raise HTTPException(
                status_code=401,
                headers={"HX-Redirect": "/auth/login"},
            )
        from starlette.responses import RedirectResponse
        raise HTTPException(status_code=307, headers={"Location": "/auth/login"})
    return user


async def require_org(request: Request) -> dict:
    """Dependency that requires an active organization."""
    user = await require_auth(request)
    org = request.session.get("org")
    if not org:
        if request.headers.get("HX-Request"):
            raise HTTPException(
                status_code=403,
                headers={"HX-Redirect": "/onboarding"},
            )
        raise HTTPException(status_code=307, headers={"Location": "/onboarding"})
    return org
