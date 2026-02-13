"""
Content alignment checking -- the brand police, but friendly.

Takes content (text or file), compares it against the brand profile
and elements, and returns scores + actionable recommendations.
"""
import asyncio
from app.database.connection import get_db, query, split_record_id
from app.core.ai_client import AIClient
from app.core.brain import get_brand_profile, get_brand_elements


async def check_content(
    brand_id: str,
    content_text: str | None = None,
    content_file: str | None = None,
    original_filename: str | None = None,
    user_id: str | None = None,
) -> str | None:
    """
    Run an alignment check on content against brand guidelines.

    Returns the content_check record ID, or None on failure.

    1. Create content_check record with status='processing'
    2. If file, extract text first
    3. Get brand_profile and brand_elements for context
    4. Call AIClient.check_alignment()
    5. Update content_check with scores and verdict
    6. Create content_recommendation records
    On error: updates status='failed'
    """
    ai = AIClient()
    check_id = None
    brand_table, brand_rid = split_record_id(brand_id)

    # checked_by is option<record<user>> — only split if user_id is provided
    if user_id:
        user_table, user_rid = split_record_id(user_id)
    else:
        user_table, user_rid = None, None

    try:
        # Step 1: Create processing content_check record
        content_type = "file" if content_file else "text"

        async with get_db() as db:
            result = await db.query(
                "CREATE content_check CONTENT {"
                "  brand: type::thing($brand_table, $brand_rid),"
                "  content_type: $content_type,"
                "  content_text: $content_text,"
                "  content_file: $content_file,"
                "  original_filename: $original_filename,"
                "  checked_by: IF $user_rid THEN type::thing($user_table, $user_rid) ELSE NONE END,"
                "  status: 'processing'"
                "}",
                {
                    "brand_table": brand_table,
                    "brand_rid": brand_rid,
                    "content_type": content_type,
                    "content_text": content_text,
                    "content_file": content_file,
                    "original_filename": original_filename,
                    "user_table": user_table,
                    "user_rid": user_rid,
                },
            )
            if result and isinstance(result[0], list) and result[0]:
                check_id = str(result[0][0]["id"])
            elif result and isinstance(result[0], dict):
                check_id = str(result[0]["id"])

        if not check_id:
            print("[Alignment] Failed to create content_check record")
            return None

        # Step 2: If file, extract text first
        text_to_check = content_text or ""
        if content_file:
            mime_type = "application/pdf"  # default
            if original_filename:
                ext = original_filename.lower().rsplit(".", 1)[-1] if "." in original_filename else ""
                mime_map = {
                    "pdf": "application/pdf",
                    "png": "image/png",
                    "jpg": "image/jpeg",
                    "jpeg": "image/jpeg",
                    "gif": "image/gif",
                    "webp": "image/webp",
                }
                mime_type = mime_map.get(ext, "application/pdf")
            text_to_check = await ai.extract_text_from_document(content_file, mime_type)

        if not text_to_check:
            text_to_check = "No content could be extracted."

        # Step 3: Get brand context
        brand_profile = await get_brand_profile(brand_id)
        brand_elements = await get_brand_elements(brand_id)

        profile_dict = {}
        if brand_profile:
            profile_dict = {
                "mission": brand_profile.get("mission", ""),
                "vision": brand_profile.get("vision", ""),
                "values": brand_profile.get("values", []),
                "personality": brand_profile.get("personality", ""),
                "tone_of_voice": brand_profile.get("tone_of_voice", ""),
                "do_list": brand_profile.get("do_list", []),
                "dont_list": brand_profile.get("dont_list", []),
                "target_audience": brand_profile.get("target_audience", ""),
                "key_messages": brand_profile.get("key_messages", []),
            }

        elements_list = []
        for el in brand_elements:
            elements_list.append({
                "element_type": el.get("element_type", ""),
                "name": el.get("name", ""),
                "value": el.get("value", ""),
                "description": el.get("description", ""),
            })

        # Small delay for mock mode realism
        if ai.mock_mode:
            await asyncio.sleep(1.5)

        # Step 4: Run alignment check
        check_result = await ai.check_alignment(
            text_to_check, profile_dict, elements_list, content_type
        )

        # Step 5: Update content_check with scores and verdict
        upd_table, upd_rid = split_record_id(check_id)
        async with get_db() as db:
            await db.query(
                "UPDATE type::thing($upd_table, $upd_rid) SET "
                "score_overall = $score_overall, "
                "score_tone = $score_tone, "
                "score_visual = $score_visual, "
                "score_message = $score_message, "
                "verdict = $verdict, "
                "status = 'completed'",
                {
                    "upd_table": upd_table,
                    "upd_rid": upd_rid,
                    "score_overall": check_result.get("score_overall", 0),
                    "score_tone": check_result.get("score_tone", 0),
                    "score_visual": check_result.get("score_visual", 0),
                    "score_message": check_result.get("score_message", 0),
                    "verdict": check_result.get("verdict", "needs_work"),
                },
            )

        # Step 6: Create content_recommendation records
        recommendations = check_result.get("recommendations", [])
        check_table, check_rid = split_record_id(check_id)
        async with get_db() as db:
            for rec in recommendations:
                await db.query(
                    "CREATE content_recommendation CONTENT {"
                    "  check: type::thing($check_table, $check_rid),"
                    "  category: $category,"
                    "  severity: $severity,"
                    "  title: $title,"
                    "  description: $description,"
                    "  example: $example"
                    "}",
                    {
                        "check_table": check_table,
                        "check_rid": check_rid,
                        "category": rec.get("category", "general"),
                        "severity": rec.get("severity", "suggestion"),
                        "title": rec.get("title", ""),
                        "description": rec.get("description", ""),
                        "example": rec.get("example"),
                    },
                )

        print(f"[Alignment] Check completed: {check_id}")
        return check_id

    except Exception as e:
        print(f"[Alignment] Check failed: {e}")
        if check_id:
            try:
                fail_table, fail_rid = split_record_id(check_id)
                async with get_db() as db:
                    await db.query(
                        "UPDATE type::thing($fail_table, $fail_rid) SET status = 'failed'",
                        {"fail_table": fail_table, "fail_rid": fail_rid},
                    )
            except Exception as update_err:
                print(f"[Alignment] Failed to update status: {update_err}")
        raise


async def get_check_status(check_id: str) -> str:
    """Get the status of a content check."""
    check_table, check_rid = split_record_id(check_id)
    result = await query(
        "SELECT status FROM type::thing($check_table, $check_rid)",
        {"check_table": check_table, "check_rid": check_rid},
    )
    if result and isinstance(result[0], list) and result[0]:
        return result[0][0].get("status", "pending")
    if result and isinstance(result[0], dict):
        return result[0].get("status", "pending")
    return "pending"


async def get_check_result(check_id: str) -> dict | None:
    """Get a content check with its recommendations."""
    # Get the check
    check_table, check_rid = split_record_id(check_id)
    check_result = await query(
        "SELECT * FROM type::thing($check_table, $check_rid)",
        {"check_table": check_table, "check_rid": check_rid},
    )
    check = None
    if check_result and isinstance(check_result[0], list) and check_result[0]:
        check = check_result[0][0]
    elif check_result and isinstance(check_result[0], dict):
        check = check_result[0]

    if not check:
        return None

    # Get recommendations
    check_table, check_rid = split_record_id(check_id)
    recs_result = await query(
        "SELECT * FROM content_recommendation "
        "WHERE check = type::thing($check_table, $check_rid) "
        "ORDER BY severity ASC, created_at ASC",
        {"check_table": check_table, "check_rid": check_rid},
    )
    recommendations = []
    if recs_result and isinstance(recs_result[0], list):
        recommendations = recs_result[0]
    elif recs_result and isinstance(recs_result[0], dict):
        # SurrealDB returned flat list of dicts — return all, not just first
        recommendations = [r for r in recs_result if isinstance(r, dict)]

    check["recommendations"] = recommendations
    return check


async def list_checks(brand_id: str) -> list[dict]:
    """Get all content checks for a brand, newest first."""
    brand_table, brand_rid = split_record_id(brand_id)
    result = await query(
        "SELECT * FROM content_check "
        "WHERE brand = type::thing($brand_table, $brand_rid) "
        "ORDER BY created_at DESC",
        {"brand_table": brand_table, "brand_rid": brand_rid},
    )
    if result and isinstance(result[0], list):
        return result[0]
    if result and isinstance(result[0], dict):
        return [r for r in result if isinstance(r, dict)]
    return []
