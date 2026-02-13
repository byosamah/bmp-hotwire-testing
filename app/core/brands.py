"""
Brand CRUD operations + dashboard statistics.

The beating heart of BMP — where brands come to life, get updated,
and occasionally get archived (but never truly die).
"""
from slugify import slugify
from app.database.connection import get_db, query, split_record_id
from app.core.error_handling import AppError, ErrorType, not_found, validation_error, duplicate_error


async def create_brand(name: str, description: str, org_id: str) -> dict | AppError:
    """Create a new brand with auto-generated slug."""
    if not name or not name.strip():
        return validation_error("Brand name is required", "name")

    name = name.strip()
    slug = slugify(name)

    if not slug:
        return validation_error("Brand name must contain at least one alphanumeric character", "name")

    org_table, org_rid = split_record_id(org_id)

    async with get_db() as db:
        # Check for duplicate slug within this org
        existing = await db.query(
            "SELECT * FROM brand WHERE slug = $slug AND org = type::thing($org_table, $org_rid)",
            {"slug": slug, "org_table": org_table, "org_rid": org_rid},
        )
        if existing and existing[0]:
            return duplicate_error("Brand", "name", name)

        # Create the brand
        result = await db.query(
            """CREATE brand CONTENT {
                name: $name,
                slug: $slug,
                description: $description,
                org: type::thing($org_table, $org_rid),
                status: 'draft'
            }""",
            {
                "name": name,
                "slug": slug,
                "description": description.strip() if description else None,
                "org_table": org_table,
                "org_rid": org_rid,
            },
        )

        if not result or not result[0]:
            return AppError(
                error_type=ErrorType.DATABASE,
                message="Failed to create brand",
                suggestion="Try again or contact support",
            )

        brand = result[0] if isinstance(result[0], dict) else result[0][0]
        return {
            "id": str(brand["id"]),
            "name": brand["name"],
            "slug": brand["slug"],
            "description": brand.get("description"),
            "status": brand["status"],
        }


async def list_brands(org_id: str) -> list:
    """Get all brands for an organization, newest first."""
    org_table, org_rid = split_record_id(org_id)
    result = await query(
        "SELECT * FROM brand WHERE org = type::thing($org_table, $org_rid) ORDER BY created_at DESC",
        {"org_table": org_table, "org_rid": org_rid},
    )
    if result and isinstance(result[0], list):
        return result[0]
    return result if result else []


async def get_brand(brand_id: str) -> dict | AppError:
    """Get a single brand with document count."""
    brand_table, brand_rid = split_record_id(brand_id)

    async with get_db() as db:
        result = await db.query(
            "SELECT * FROM type::thing($brand_table, $brand_rid)",
            {"brand_table": brand_table, "brand_rid": brand_rid},
        )
        if not result or not result[0]:
            return not_found("Brand", brand_id)

        brand = result[0] if isinstance(result[0], dict) else result[0][0]

        # Get document count for this brand
        doc_result = await db.query(
            "SELECT count() FROM brand_document WHERE brand = type::thing($brand_table, $brand_rid) GROUP ALL",
            {"brand_table": brand_table, "brand_rid": brand_rid},
        )
        doc_count = 0
        if doc_result and doc_result[0]:
            count_data = doc_result[0] if isinstance(doc_result[0], dict) else (doc_result[0][0] if doc_result[0] else {})
            doc_count = count_data.get("count", 0)

        # Check if brain profile exists
        profile_result = await db.query(
            "SELECT * FROM brand_profile WHERE brand = type::thing($brand_table, $brand_rid) ORDER BY version DESC LIMIT 1",
            {"brand_table": brand_table, "brand_rid": brand_rid},
        )
        brain_status = "none"
        if profile_result and profile_result[0]:
            profile = profile_result[0] if isinstance(profile_result[0], dict) else (profile_result[0][0] if profile_result[0] else {})
            brain_status = profile.get("status", "none")

        brand["doc_count"] = doc_count
        brand["brain_status"] = brain_status
        return brand


async def update_brand(brand_id: str, name: str = None, description: str = None, status: str = None) -> dict | AppError:
    """Update brand fields. Only non-None fields are updated."""
    brand_table, brand_rid = split_record_id(brand_id)
    updates = []
    params = {"brand_table": brand_table, "brand_rid": brand_rid}

    if name is not None:
        name = name.strip()
        if not name:
            return validation_error("Brand name cannot be empty", "name")
        updates.append("name = $name")
        updates.append("slug = $slug")
        params["name"] = name
        params["slug"] = slugify(name)

    if description is not None:
        updates.append("description = $description")
        params["description"] = description.strip() if description else None

    if status is not None:
        if status not in ("draft", "active", "archived"):
            return validation_error("Status must be draft, active, or archived", "status")
        updates.append("status = $status")
        params["status"] = status

    if not updates:
        return validation_error("No fields to update")

    updates.append("updated_at = time::now()")
    set_clause = ", ".join(updates)

    async with get_db() as db:
        result = await db.query(
            f"UPDATE type::thing($brand_table, $brand_rid) SET {set_clause}",
            params,
        )
        if not result or not result[0]:
            return not_found("Brand", brand_id)

        brand = result[0] if isinstance(result[0], dict) else result[0][0]
        return brand


async def archive_brand(brand_id: str) -> dict | AppError:
    """Archive a brand (soft delete)."""
    return await update_brand(brand_id, status="archived")


async def get_dashboard_stats(org_id: str) -> dict:
    """Get dashboard statistics for an organization.

    Returns a dict with brand_count, doc_count, check_count, avg_score,
    recent_brands, and recent_checks.
    """
    org_table, org_rid = split_record_id(org_id)

    async with get_db() as db:
        # Brand count (exclude archived)
        brand_result = await db.query(
            "SELECT count() FROM brand WHERE org = type::thing($org_table, $org_rid) AND status != 'archived' GROUP ALL",
            {"org_table": org_table, "org_rid": org_rid},
        )
        brand_count = 0
        if brand_result and brand_result[0]:
            data = brand_result[0] if isinstance(brand_result[0], dict) else (brand_result[0][0] if brand_result[0] else {})
            brand_count = data.get("count", 0)

        # Document count across all brands in org
        doc_result = await db.query(
            "SELECT count() FROM brand_document WHERE brand.org = type::thing($org_table, $org_rid) GROUP ALL",
            {"org_table": org_table, "org_rid": org_rid},
        )
        doc_count = 0
        if doc_result and doc_result[0]:
            data = doc_result[0] if isinstance(doc_result[0], dict) else (doc_result[0][0] if doc_result[0] else {})
            doc_count = data.get("count", 0)

        # Content check count + average score
        check_result = await db.query(
            "SELECT count(), math::mean(score_overall) AS avg_score FROM content_check WHERE brand.org = type::thing($org_table, $org_rid) AND status = 'completed' GROUP ALL",
            {"org_table": org_table, "org_rid": org_rid},
        )
        check_count = 0
        avg_score = 0
        if check_result and check_result[0]:
            data = check_result[0] if isinstance(check_result[0], dict) else (check_result[0][0] if check_result[0] else {})
            check_count = data.get("count", 0)
            avg_score = round(data.get("avg_score", 0) or 0)

        # Recent brands (last 5)
        recent_brands_result = await db.query(
            "SELECT * FROM brand WHERE org = type::thing($org_table, $org_rid) ORDER BY created_at DESC LIMIT 5",
            {"org_table": org_table, "org_rid": org_rid},
        )
        recent_brands = []
        if recent_brands_result and recent_brands_result[0]:
            recent_brands = recent_brands_result[0] if isinstance(recent_brands_result[0], list) else [recent_brands_result[0]]

        # Recent checks (last 5)
        recent_checks_result = await db.query(
            "SELECT * FROM content_check WHERE brand.org = type::thing($org_table, $org_rid) ORDER BY created_at DESC LIMIT 5",
            {"org_table": org_table, "org_rid": org_rid},
        )
        recent_checks = []
        if recent_checks_result and recent_checks_result[0]:
            recent_checks = recent_checks_result[0] if isinstance(recent_checks_result[0], list) else [recent_checks_result[0]]

        return {
            "brand_count": brand_count,
            "doc_count": doc_count,
            "check_count": check_count,
            "avg_score": avg_score,
            "recent_brands": recent_brands,
            "recent_checks": recent_checks,
        }
