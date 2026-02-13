"""
BMP — Brand Management Platform
FastAPI + HTMX + SurrealDB + DaisyUI

The app that makes brand consistency not just possible, but inevitable.
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.middleware.csrf import CSRFMiddleware
from app.middleware.current_context import CurrentContextMiddleware
from app.database.connection import init_schema


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown lifecycle."""
    settings = get_settings()
    print(f"[BMP] Starting up... Mock mode: {settings.mock_mode}")
    try:
        await init_schema()
    except Exception as e:
        print(f"[BMP] Schema init failed (DB may not be running): {e}")
    yield
    print("[BMP] Shutting down...")


app = FastAPI(
    title="BMP — Brand Management Platform",
    lifespan=lifespan,
)

settings = get_settings()

# Middleware (order matters — outermost first)
app.add_middleware(CurrentContextMiddleware)
app.add_middleware(CSRFMiddleware)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="bmp_session",
    max_age=43200,  # 12 hours
)

# Static file serving for uploads
app.mount("/uploads", StaticFiles(directory=str(settings.upload_dir)), name="uploads")

# Templates
templates = Jinja2Templates(directory="app/templates")


# Register routes
from app.routes.auth import router as auth_router
from app.routes.brands import router as brands_router
from app.routes.documents import router as documents_router
from app.routes.brain import router as brain_router
from app.routes.alignment import router as alignment_router

app.include_router(auth_router)
app.include_router(brands_router)
app.include_router(documents_router)
app.include_router(brain_router)
app.include_router(alignment_router)


@app.get("/")
async def home(request: Request):
    """Redirect to dashboard if logged in, otherwise to login."""
    if request.session.get("user"):
        from starlette.responses import RedirectResponse
        return RedirectResponse("/dashboard", status_code=303)
    return templates.TemplateResponse("pages/auth/login.html", {
        "request": request,
    })


@app.get("/dashboard")
async def dashboard(request: Request):
    """Main dashboard with brand stats."""
    user = request.session.get("user")
    if not user:
        from starlette.responses import RedirectResponse
        return RedirectResponse("/auth/login", status_code=303)

    org = request.session.get("org")
    if not org:
        from starlette.responses import RedirectResponse
        return RedirectResponse("/onboarding", status_code=303)

    # Get dashboard stats
    from app.core.brands import get_dashboard_stats
    stats = await get_dashboard_stats(org["id"])

    return templates.TemplateResponse("pages/dashboard.html", {
        "request": request,
        "user": user,
        "org": org,
        "stats": stats,
    })


@app.get("/onboarding")
async def onboarding_page(request: Request):
    """Organization creation page for new users."""
    user = request.session.get("user")
    if not user:
        from starlette.responses import RedirectResponse
        return RedirectResponse("/auth/login", status_code=303)
    return templates.TemplateResponse("pages/auth/onboarding.html", {
        "request": request,
        "user": user,
    })


@app.post("/onboarding")
async def create_org(request: Request):
    """Handle org creation from onboarding."""
    from starlette.responses import RedirectResponse, HTMLResponse
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/auth/login", status_code=303)

    form = await request.form()
    org_name = form.get("org_name", "").strip()

    if not org_name:
        return templates.TemplateResponse("pages/auth/onboarding.html", {
            "request": request,
            "user": user,
            "error": "Organization name is required",
        })

    from app.core.auth import create_organization
    result = await create_organization(org_name, user["id"])

    if isinstance(result, dict):
        request.session["org"] = result
        if request.headers.get("HX-Request"):
            response = HTMLResponse("")
            response.headers["HX-Redirect"] = "/dashboard"
            return response
        return RedirectResponse("/dashboard", status_code=303)

    return templates.TemplateResponse("pages/auth/onboarding.html", {
        "request": request,
        "user": user,
        "error": result.message,
    })
