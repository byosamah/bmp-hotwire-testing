"""
Brand Brain routes -- HTMX-powered brain generation and viewing.

GET  /brands/{brand_id}/brain          -- brain overview page
POST /brands/{brand_id}/brain/generate -- trigger brain generation
GET  /brands/{brand_id}/brain/status   -- poll endpoint for progress
"""
from fastapi import APIRouter, Request, Depends
from fastapi.templating import Jinja2Templates
from starlette.responses import HTMLResponse, RedirectResponse

from app.dependencies.auth import require_auth, require_org
from app.core.brain import (
    generate_brain,
    get_brain_status,
    get_brand_profile,
    get_brand_elements,
)
from app.core.background import run_background

router = APIRouter(prefix="/brands/{brand_id}/brain", tags=["brain"])
templates = Jinja2Templates(directory="app/templates")


def _build_brain_context(
    request: Request,
    brand_id: str,
    user: dict,
    org: dict,
    status: str,
    profile: dict | None = None,
    elements: list[dict] | None = None,
) -> dict:
    """Build the template context for brain views."""
    elements = elements or []
    colors = [e for e in elements if e.get("element_type") == "color"]
    fonts = [e for e in elements if e.get("element_type") == "font"]
    logo_rules = [e for e in elements if e.get("element_type") == "logo_usage"]
    imagery = [e for e in elements if e.get("element_type") == "imagery_style"]

    return {
        "request": request,
        "user": user,
        "org": org,
        "brand_id": brand_id,
        "brand": {"id": brand_id},
        "status": status,
        "profile": profile,
        "colors": colors,
        "fonts": fonts,
        "logo_rules": logo_rules,
        "imagery": imagery,
    }


@router.get("")
async def brain_page(
    request: Request,
    brand_id: str,
    user: dict = Depends(require_auth),
    org: dict = Depends(require_org),
):
    """Brain overview page with tabs for profile, colors, typography, tone, imagery."""
    status = await get_brain_status(brand_id)
    profile = await get_brand_profile(brand_id) if status == "completed" else None
    elements = await get_brand_elements(brand_id) if status == "completed" else []

    context = _build_brain_context(
        request, brand_id, user, org, status, profile, elements
    )

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse("partials/brain/status.html", context)

    return templates.TemplateResponse("pages/brands/brain.html", context)


@router.post("/generate")
async def brain_generate(
    request: Request,
    brand_id: str,
    user: dict = Depends(require_auth),
    org: dict = Depends(require_org),
):
    """Trigger brain generation as a background task."""
    task_id = f"brain-{brand_id}"
    await run_background(task_id, generate_brain, brand_id)

    context = _build_brain_context(
        request, brand_id, user, org, status="processing"
    )

    return templates.TemplateResponse("partials/brain/status.html", context)


@router.get("/status")
async def brain_status(
    request: Request,
    brand_id: str,
    user: dict = Depends(require_auth),
    org: dict = Depends(require_org),
):
    """Poll endpoint for brain generation progress. Returns status partial."""
    status = await get_brain_status(brand_id)
    profile = None
    elements = []

    if status == "completed":
        profile = await get_brand_profile(brand_id)
        elements = await get_brand_elements(brand_id)

    context = _build_brain_context(
        request, brand_id, user, org, status, profile, elements
    )

    return templates.TemplateResponse("partials/brain/status.html", context)
