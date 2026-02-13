"""
Brand HTMX routes — list, create, detail, update, archive.

Handles both full-page loads and HTMX partial responses.
"""
from fastapi import APIRouter, Request, Form
from fastapi.templating import Jinja2Templates
from starlette.responses import HTMLResponse, RedirectResponse

from app.core.brands import create_brand, list_brands, get_brand, update_brand, archive_brand
from app.core.error_handling import AppError

router = APIRouter(prefix="/brands", tags=["brands"])
templates = Jinja2Templates(directory="app/templates")


@router.get("")
async def list_brands_page(request: Request):
    """Brand listing page — shows all brands for the current org."""
    user = request.session.get("user")
    org = request.session.get("org")
    if not user or not org:
        return RedirectResponse("/auth/login", status_code=303)

    brands = await list_brands(org["id"])

    return templates.TemplateResponse("pages/brands/list.html", {
        "request": request,
        "user": user,
        "org": org,
        "brands": brands,
    })


@router.get("/new")
async def new_brand_page(request: Request):
    """Brand creation form page."""
    user = request.session.get("user")
    org = request.session.get("org")
    if not user or not org:
        return RedirectResponse("/auth/login", status_code=303)

    return templates.TemplateResponse("pages/brands/new.html", {
        "request": request,
        "user": user,
        "org": org,
    })


@router.post("")
async def create_brand_route(
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
):
    """Create a new brand via HTMX form submit."""
    user = request.session.get("user")
    org = request.session.get("org")
    if not user or not org:
        if request.headers.get("HX-Request"):
            response = HTMLResponse("")
            response.headers["HX-Redirect"] = "/auth/login"
            return response
        return RedirectResponse("/auth/login", status_code=303)

    result = await create_brand(name, description, org["id"])

    if isinstance(result, AppError):
        return templates.TemplateResponse("pages/brands/new.html", {
            "request": request,
            "user": user,
            "org": org,
            "error": result.message,
            "name": name,
            "description": description,
        })

    # Redirect to brand detail page
    brand_id = result["id"]
    if request.headers.get("HX-Request"):
        response = HTMLResponse("")
        response.headers["HX-Redirect"] = f"/brands/{brand_id}"
        return response

    return RedirectResponse(f"/brands/{brand_id}", status_code=303)


@router.get("/{brand_id}")
async def brand_detail_page(request: Request, brand_id: str):
    """Brand detail page with tabs."""
    user = request.session.get("user")
    org = request.session.get("org")
    if not user or not org:
        return RedirectResponse("/auth/login", status_code=303)

    brand = await get_brand(brand_id)
    if isinstance(brand, AppError):
        return templates.TemplateResponse("pages/brands/list.html", {
            "request": request,
            "user": user,
            "org": org,
            "brands": [],
            "error": brand.message,
        })

    return templates.TemplateResponse("pages/brands/detail.html", {
        "request": request,
        "user": user,
        "org": org,
        "brand": brand,
    })


@router.get("/{brand_id}/edit")
async def edit_brand_form(request: Request, brand_id: str):
    """Return the inline edit form partial."""
    user = request.session.get("user")
    org = request.session.get("org")
    if not user or not org:
        return HTMLResponse("Unauthorized", status_code=401)

    brand = await get_brand(brand_id)
    if isinstance(brand, AppError):
        return HTMLResponse(f"<div class='alert alert-error'>{brand.message}</div>", status_code=404)

    return templates.TemplateResponse("partials/brands/edit_form.html", {
        "request": request,
        "brand": brand,
    })


@router.put("/{brand_id}")
async def update_brand_route(
    request: Request,
    brand_id: str,
    name: str = Form(None),
    description: str = Form(None),
    status: str = Form(None),
):
    """Update a brand via HTMX."""
    user = request.session.get("user")
    org = request.session.get("org")
    if not user or not org:
        return HTMLResponse("Unauthorized", status_code=401)

    result = await update_brand(brand_id, name=name, description=description, status=status)

    if isinstance(result, AppError):
        if request.headers.get("HX-Request"):
            return HTMLResponse(
                f"<div class='alert alert-error'>{result.message}</div>",
                status_code=result.status_code,
            )
        return templates.TemplateResponse("pages/brands/detail.html", {
            "request": request,
            "user": user,
            "org": org,
            "brand": await get_brand(brand_id),
            "error": result.message,
        })

    if request.headers.get("HX-Request"):
        response = HTMLResponse("")
        response.headers["HX-Redirect"] = f"/brands/{brand_id}"
        return response

    return RedirectResponse(f"/brands/{brand_id}", status_code=303)


@router.delete("/{brand_id}")
async def delete_brand_route(request: Request, brand_id: str):
    """Archive a brand (soft delete) via HTMX."""
    user = request.session.get("user")
    org = request.session.get("org")
    if not user or not org:
        return HTMLResponse("Unauthorized", status_code=401)

    result = await archive_brand(brand_id)

    if isinstance(result, AppError):
        return HTMLResponse(
            f"<div class='alert alert-error'>{result.message}</div>",
            status_code=result.status_code,
        )

    if request.headers.get("HX-Request"):
        response = HTMLResponse("")
        response.headers["HX-Redirect"] = "/brands"
        return response

    return RedirectResponse("/brands", status_code=303)
