"""
Document upload, listing, and deletion for brands.

Handles file storage on disk + metadata in SurrealDB.
Supports PDF, PNG, JPEG, and WebP uploads.
"""
import uuid
import os
from pathlib import Path

import aiofiles

from app.config import get_settings
from app.database.connection import get_db, query, split_record_id
from app.core.error_handling import AppError, ErrorType, not_found, validation_error


ALLOWED_TYPES = {"application/pdf", "image/png", "image/jpeg", "image/webp"}

CATEGORY_CHOICES = {"strategy", "visual", "tone", "guidelines", "example"}


def _safe_brand_dir(brand_id: str) -> str:
    """Convert brand:xyz to brand_xyz for filesystem safety."""
    return brand_id.replace(":", "_")


async def upload_document(brand_id: str, file, category: str) -> dict | AppError:
    """Upload a document file and create a DB record.

    Args:
        brand_id: The SurrealDB brand record ID (e.g., 'brand:abc123')
        file: FastAPI UploadFile object
        category: One of strategy/visual/tone/guidelines/example
    """
    settings = get_settings()

    # Validate category
    if category not in CATEGORY_CHOICES:
        return validation_error(
            f"Category must be one of: {', '.join(sorted(CATEGORY_CHOICES))}",
            "category",
        )

    # Validate file type
    content_type = file.content_type or ""
    if content_type not in ALLOWED_TYPES:
        return validation_error(
            f"File type '{content_type}' not allowed. Accepted: PDF, PNG, JPEG, WebP",
            "file",
        )

    # Read file content and check size
    content = await file.read()
    if len(content) > settings.max_upload_bytes:
        return validation_error(
            f"File too large. Maximum size is {settings.max_upload_size_mb}MB",
            "file",
        )

    if len(content) == 0:
        return validation_error("File is empty", "file")

    # Generate unique filename
    original_name = file.filename or "unnamed"
    # Sanitize original name — keep only safe characters
    safe_original = "".join(c for c in original_name if c.isalnum() or c in ".-_ ")
    if not safe_original:
        safe_original = "unnamed"
    unique_name = f"{uuid.uuid4().hex}_{safe_original}"

    # Create brand upload directory
    safe_brand_id = _safe_brand_dir(brand_id)
    brand_dir = settings.upload_dir / "brands" / safe_brand_id
    brand_dir.mkdir(parents=True, exist_ok=True)

    file_path = brand_dir / unique_name
    relative_path = f"uploads/brands/{safe_brand_id}/{unique_name}"

    # Write file to disk
    try:
        async with aiofiles.open(file_path, "wb") as f:
            await f.write(content)
    except OSError as e:
        return AppError(
            error_type=ErrorType.FILE_ERROR,
            message=f"Failed to save file: {e}",
            suggestion="Check disk space and permissions",
        )

    # Create database record
    brand_table, brand_rid = split_record_id(brand_id)

    async with get_db() as db:
        result = await db.query(
            """CREATE brand_document CONTENT {
                brand: type::thing($brand_table, $brand_rid),
                filename: $filename,
                original_name: $original_name,
                file_path: $file_path,
                file_size: $file_size,
                mime_type: $mime_type,
                category: $category,
                processing_status: 'pending'
            }""",
            {
                "brand_table": brand_table,
                "brand_rid": brand_rid,
                "filename": unique_name,
                "original_name": original_name,
                "file_path": relative_path,
                "file_size": len(content),
                "mime_type": content_type,
                "category": category,
            },
        )

        if not result or not result[0]:
            # Clean up file on DB failure
            try:
                os.remove(file_path)
            except OSError:
                pass
            return AppError(
                error_type=ErrorType.DATABASE,
                message="Failed to save document record",
                suggestion="Try uploading again",
            )

        doc = result[0] if isinstance(result[0], dict) else result[0][0]
        return {
            "id": str(doc["id"]),
            "filename": doc["filename"],
            "original_name": doc["original_name"],
            "file_path": doc["file_path"],
            "file_size": doc["file_size"],
            "mime_type": doc["mime_type"],
            "category": doc["category"],
        }


async def list_documents(brand_id: str) -> list:
    """Get all documents for a brand, newest first."""
    brand_table, brand_rid = split_record_id(brand_id)
    result = await query(
        "SELECT * FROM brand_document WHERE brand = type::thing($brand_table, $brand_rid) ORDER BY created_at DESC",
        {"brand_table": brand_table, "brand_rid": brand_rid},
    )
    if result and isinstance(result[0], list):
        return result[0]
    return result if result else []


async def get_document(doc_id: str) -> dict | AppError:
    """Get a single document by ID."""
    doc_table, doc_rid = split_record_id(doc_id)
    result = await query(
        "SELECT * FROM type::thing($doc_table, $doc_rid)",
        {"doc_table": doc_table, "doc_rid": doc_rid},
    )
    if not result or not result[0]:
        return not_found("Document", doc_id)

    doc = result[0] if isinstance(result[0], dict) else result[0][0]
    return doc


async def delete_document(doc_id: str) -> dict | AppError:
    """Delete a document — removes both the file and DB record."""
    settings = get_settings()

    # Get document first to find the file path
    doc = await get_document(doc_id)
    if isinstance(doc, AppError):
        return doc

    file_path = settings.upload_dir.parent / doc["file_path"]

    # Delete from database
    async with get_db() as db:
        doc_table, doc_rid = split_record_id(doc_id)
        result = await db.query(
            "DELETE type::thing($doc_table, $doc_rid)",
            {"doc_table": doc_table, "doc_rid": doc_rid},
        )

    # Delete file from disk (don't fail if file is already gone)
    try:
        if file_path.exists():
            os.remove(file_path)
    except OSError:
        pass  # File cleanup is best-effort

    return {"deleted": True, "id": doc_id}


def format_file_size(size_bytes: int) -> str:
    """Human-readable file size for templates."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    else:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
