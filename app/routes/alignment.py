"""
Content Alignment routes -- HTMX-powered content checking.

GET  /brands/{brand_id}/check              -- check form page
POST /brands/{brand_id}/check              -- submit content for checking
GET  /brands/{brand_id}/check/{check_id}   -- check result page
GET  /brands/{brand_id}/check/{check_id}/status -- poll endpoint
"""
import shutil
from pathlib import Path

from fastapi import APIRouter, Request, Depends, UploadFile, File, Form
from fastapi.templating import Jinja2Templates
from starlette.responses import HTMLResponse

from app.config import get_settings
from app.dependencies.auth import require_auth, require_org
from app.core.alignment import (
    check_content,
    get_check_status,
    get_check_result,
    list_checks,
)

router = APIRouter(prefix="/brands/{brand_id}/check", tags=["alignment"])
templates = Jinja2Templates(directory="app/templates")


@router.get("")
async def check_form_page(
    request: Request,
    brand_id: str,
    user: dict = Depends(require_auth),
    org: dict = Depends(require_org),
):
    """Check content form page with recent checks list."""
    recent_checks = await list_checks(brand_id)

    context = {
        "request": request,
        "user": user,
        "org": org,
        "brand_id": brand_id,
        "brand": {"id": brand_id},
        "checks": recent_checks,
    }

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            "partials/alignment/check_panel.html", context
        )

    return templates.TemplateResponse("pages/brands/check.html", context)


@router.post("")
async def submit_check(
    request: Request,
    brand_id: str,
    user: dict = Depends(require_auth),
    org: dict = Depends(require_org),
    content_text: str = Form(None),
    file: UploadFile = File(None),
):
    """Submit content for alignment checking. Accepts text or file upload."""
    settings = get_settings()

    content_file = None
    original_filename = None

    # Handle file upload
    if file and file.filename:
        original_filename = file.filename
        upload_dir = settings.upload_dir / "checks"
        upload_dir.mkdir(parents=True, exist_ok=True)

        import uuid
        ext = Path(file.filename).suffix
        safe_name = f"{uuid.uuid4().hex}{ext}"
        file_path = upload_dir / safe_name

        with open(file_path, "wb") as f:
            content = await file.read()
            f.write(content)

        content_file = str(file_path)

    # Validate: need either text or file
    if not content_text and not content_file:
        recent_checks = await list_checks(brand_id)
        return templates.TemplateResponse("pages/brands/check.html", {
            "request": request,
            "user": user,
            "org": org,
            "brand_id": brand_id,
            "brand": {"id": brand_id},
            "checks": recent_checks,
            "error": "Please provide text or upload a file to check.",
        })

    # Run check synchronously -- mock mode is fast (~1.5s),
    # and we need the check_id for the result redirect.
    user_id = user.get("id")

    check_id = await check_content(
        brand_id=brand_id,
        content_text=content_text,
        content_file=content_file,
        original_filename=original_filename,
        user_id=user_id,
    )

    if not check_id:
        recent_checks = await list_checks(brand_id)
        context = {
            "request": request,
            "user": user,
            "org": org,
            "brand_id": brand_id,
            "brand": {"id": brand_id},
            "checks": recent_checks,
            "error": "Failed to create content check. Please try again.",
        }
        if request.headers.get("HX-Request"):
            return templates.TemplateResponse(
                "partials/alignment/check_panel.html", context
            )
        return templates.TemplateResponse("pages/brands/check.html", context)

    # Redirect to the result page
    if request.headers.get("HX-Request"):
        response = HTMLResponse("")
        response.headers["HX-Redirect"] = f"/brands/{brand_id}/check/{check_id}"
        return response

    from starlette.responses import RedirectResponse
    return RedirectResponse(
        f"/brands/{brand_id}/check/{check_id}", status_code=303
    )


@router.get("/{check_id}")
async def check_result_page(
    request: Request,
    brand_id: str,
    check_id: str,
    user: dict = Depends(require_auth),
    org: dict = Depends(require_org),
):
    """Check result page with scores and recommendations."""
    result = await get_check_result(check_id)

    if not result:
        return HTMLResponse(
            '<div class="alert alert-error">Check not found.</div>',
            status_code=404,
        )

    # Group recommendations by severity
    recommendations = result.get("recommendations", [])
    critical = [r for r in recommendations if r.get("severity") == "critical"]
    suggestions = [r for r in recommendations if r.get("severity") == "suggestion"]
    praises = [r for r in recommendations if r.get("severity") == "praise"]

    context = {
        "request": request,
        "user": user,
        "org": org,
        "brand_id": brand_id,
        "brand": {"id": brand_id},
        "check": result,
        "recommendations": recommendations,
        "critical": critical,
        "suggestions": suggestions,
        "praises": praises,
    }

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            "partials/alignment/score_card.html", context
        )

    return templates.TemplateResponse("pages/brands/check_result.html", context)


@router.get("/{check_id}/status")
async def check_status_poll(
    request: Request,
    brand_id: str,
    check_id: str,
    user: dict = Depends(require_auth),
    org: dict = Depends(require_org),
):
    """Poll endpoint for check progress. Redirects when done."""
    status = await get_check_status(check_id)

    context = {
        "request": request,
        "user": user,
        "org": org,
        "brand_id": brand_id,
        "brand": {"id": brand_id},
        "check_id": check_id,
        "check_status": status,
    }

    # If completed, redirect to result page
    if status == "completed":
        response = HTMLResponse("")
        response.headers["HX-Redirect"] = f"/brands/{brand_id}/check/{check_id}"
        return response

    return templates.TemplateResponse(
        "partials/alignment/check_status.html", context
    )
