"""
Auth routes — signup, login, logout.
"""
from fastapi import APIRouter, Request, Form
from fastapi.templating import Jinja2Templates
from starlette.responses import HTMLResponse, RedirectResponse

from app.core.auth import signup, login, get_user_orgs
from app.core.error_handling import AppError

router = APIRouter(prefix="/auth", tags=["auth"])
templates = Jinja2Templates(directory="app/templates")


def _error_html(msg: str) -> str:
    """Render an inline error alert for HTMX swap."""
    return (
        f'<div class="alert alert-error mb-4" x-data="{{ show: true }}" x-show="show" x-transition>'
        f'<svg xmlns="http://www.w3.org/2000/svg" class="stroke-current shrink-0 h-6 w-6" fill="none" viewBox="0 0 24 24">'
        f'<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2m7-2a9 9 0 11-18 0 9 9 0 0118 0z" />'
        f'</svg><span>{msg}</span></div>'
    )


@router.get("/login")
async def login_page(request: Request):
    if request.session.get("user"):
        return RedirectResponse("/dashboard", status_code=303)
    return templates.TemplateResponse("pages/auth/login.html", {
        "request": request,
    })


@router.post("/login")
async def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
):
    result = await login(email, password)

    if isinstance(result, AppError):
        if request.headers.get("HX-Request"):
            return HTMLResponse(_error_html(result.message))
        return templates.TemplateResponse("pages/auth/login.html", {
            "request": request,
            "error": result.message,
            "email": email,
        })

    # Store user in session
    request.session["user"] = {
        "id": result["id"],
        "email": result["email"],
        "name": result["name"],
    }
    request.session["db_token"] = result["token"]

    # Check if user has an org
    orgs = await get_user_orgs(result["id"])
    if orgs:
        request.session["org"] = {
            "id": str(orgs[0]["id"]) if "id" in orgs[0] else str(orgs[0].get("org", {}).get("id", "")),
            "name": orgs[0].get("name", orgs[0].get("org", {}).get("name", "")),
            "slug": orgs[0].get("slug", orgs[0].get("org", {}).get("slug", "")),
        }
        redirect_url = "/dashboard"
    else:
        redirect_url = "/onboarding"

    if request.headers.get("HX-Request"):
        response = HTMLResponse("")
        response.headers["HX-Redirect"] = redirect_url
        return response

    return RedirectResponse(redirect_url, status_code=303)


@router.get("/signup")
async def signup_page(request: Request):
    if request.session.get("user"):
        return RedirectResponse("/dashboard", status_code=303)
    return templates.TemplateResponse("pages/auth/signup.html", {
        "request": request,
    })


@router.post("/signup")
async def signup_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    name: str = Form(...),
):
    is_htmx = request.headers.get("HX-Request")

    # Basic validation
    if len(password) < 8:
        if is_htmx:
            return HTMLResponse(_error_html("Password must be at least 8 characters"))
        return templates.TemplateResponse("pages/auth/signup.html", {
            "request": request,
            "error": "Password must be at least 8 characters",
            "email": email,
            "name": name,
        })

    result = await signup(email, password, name)

    if isinstance(result, AppError):
        if is_htmx:
            return HTMLResponse(_error_html(result.message))
        return templates.TemplateResponse("pages/auth/signup.html", {
            "request": request,
            "error": result.message,
            "email": email,
            "name": name,
        })

    # Auto-login after signup
    request.session["user"] = {
        "id": result["id"],
        "email": result["email"],
        "name": result["name"],
    }
    request.session["db_token"] = result["token"]

    if request.headers.get("HX-Request"):
        response = HTMLResponse("")
        response.headers["HX-Redirect"] = "/onboarding"
        return response

    return RedirectResponse("/onboarding", status_code=303)


@router.post("/logout")
async def logout(request: Request):
    request.session.clear()
    if request.headers.get("HX-Request"):
        response = HTMLResponse("")
        response.headers["HX-Redirect"] = "/auth/login"
        return response
    return RedirectResponse("/auth/login", status_code=303)
