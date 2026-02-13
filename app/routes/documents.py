"""
Document HTMX routes — upload, list, delete.

All routes are nested under /brands/{brand_id}/documents.
"""
from fastapi import APIRouter, Request, UploadFile, File, Form
from fastapi.templating import Jinja2Templates
from starlette.responses import HTMLResponse

from app.core.documents import upload_document, list_documents, delete_document, format_file_size
from app.core.error_handling import AppError

router = APIRouter(prefix="/brands/{brand_id}/documents", tags=["documents"])
templates = Jinja2Templates(directory="app/templates")

# Make format_file_size available in templates
templates.env.globals["format_file_size"] = format_file_size


@router.get("")
async def document_list(request: Request, brand_id: str):
    """Document list partial — loaded via HTMX tab click."""
    user = request.session.get("user")
    org = request.session.get("org")
    if not user or not org:
        return HTMLResponse("Unauthorized", status_code=401)

    documents = await list_documents(brand_id)

    return templates.TemplateResponse("partials/documents/doc_list.html", {
        "request": request,
        "brand_id": brand_id,
        "documents": documents,
        "format_file_size": format_file_size,
    })


@router.post("")
async def upload_document_route(
    request: Request,
    brand_id: str,
    file: UploadFile = File(...),
    category: str = Form("guidelines"),
):
    """Upload a document via HTMX multipart form."""
    user = request.session.get("user")
    org = request.session.get("org")
    if not user or not org:
        return HTMLResponse("Unauthorized", status_code=401)

    result = await upload_document(brand_id, file, category)

    if isinstance(result, AppError):
        return HTMLResponse(
            f"""<div class="alert alert-error shadow-lg mb-4">
                <svg xmlns="http://www.w3.org/2000/svg" class="stroke-current shrink-0 h-6 w-6" fill="none" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2m7-2a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
                <span>{result.message}</span>
            </div>""",
            status_code=result.status_code,
        )

    # Re-fetch and return the updated document list
    documents = await list_documents(brand_id)

    return templates.TemplateResponse("partials/documents/doc_list.html", {
        "request": request,
        "brand_id": brand_id,
        "documents": documents,
        "format_file_size": format_file_size,
        "success": f"'{result['original_name']}' uploaded successfully",
    })


@router.delete("/{doc_id}")
async def delete_document_route(request: Request, brand_id: str, doc_id: str):
    """Delete a document via HTMX."""
    user = request.session.get("user")
    org = request.session.get("org")
    if not user or not org:
        return HTMLResponse("Unauthorized", status_code=401)

    result = await delete_document(doc_id)

    if isinstance(result, AppError):
        return HTMLResponse(
            f"""<div class="alert alert-error shadow-lg mb-4">
                <span>{result.message}</span>
            </div>""",
            status_code=result.status_code,
        )

    # Re-fetch and return the updated document list
    documents = await list_documents(brand_id)

    return templates.TemplateResponse("partials/documents/doc_list.html", {
        "request": request,
        "brand_id": brand_id,
        "documents": documents,
        "format_file_size": format_file_size,
        "success": "Document deleted",
    })
