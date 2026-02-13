"""
Brand Brain generation -- orchestrates AI analysis of brand documents.

This is where the magic happens: documents go in, a complete brand
profile comes out. Colors, fonts, tone, personality -- the works.
"""
import asyncio
from app.database.connection import get_db, query, split_record_id
from app.core.ai_client import AIClient


async def generate_brain(brand_id: str) -> None:
    """
    Generate (or regenerate) the brand brain.

    1. Create brand_profile record with status='processing'
    2. Fetch all brand_documents for the brand
    3. Extract text from each document via AIClient
    4. Analyze brand via AIClient
    5. Extract brand elements via AIClient
    6. Update brand_profile with results (status='completed')
    7. Create brand_element records

    On error: updates status='failed'
    """
    ai = AIClient()
    profile_id = None
    brand_table, brand_rid = split_record_id(brand_id)

    try:
        # Step 1: Create a processing brand_profile record
        async with get_db() as db:
            # Get current version number
            existing = await db.query(
                "SELECT * FROM brand_profile "
                "WHERE brand = type::thing($brand_table, $brand_rid) "
                "ORDER BY created_at DESC LIMIT 1",
                {"brand_table": brand_table, "brand_rid": brand_rid},
            )
            next_version = 1
            if existing and isinstance(existing[0], list) and existing[0]:
                next_version = (existing[0][0].get("version", 0) or 0) + 1
            elif existing and isinstance(existing[0], dict):
                next_version = (existing[0].get("version", 0) or 0) + 1

            result = await db.query(
                "CREATE brand_profile CONTENT {"
                "  brand: type::thing($brand_table, $brand_rid),"
                "  version: $version,"
                "  status: 'processing'"
                "}",
                {"brand_table": brand_table, "brand_rid": brand_rid, "version": next_version},
            )
            if result and isinstance(result[0], list) and result[0]:
                profile_id = str(result[0][0]["id"])
            elif result and isinstance(result[0], dict):
                profile_id = str(result[0]["id"])

        if not profile_id:
            print(f"[Brain] Failed to create brand_profile for brand {brand_id}")
            return

        # Step 2: Fetch all brand_documents
        async with get_db() as db:
            docs_result = await db.query(
                "SELECT * FROM brand_document WHERE brand = type::thing($brand_table, $brand_rid)",
                {"brand_table": brand_table, "brand_rid": brand_rid},
            )
            documents = []
            if docs_result:
                if isinstance(docs_result[0], list):
                    documents = docs_result[0]
                elif isinstance(docs_result[0], dict):
                    documents = [docs_result[0]]

        # Step 3: Extract text from each document
        documents_text = []
        for doc in documents:
            # Use already-extracted text if available
            if doc.get("extracted_text"):
                documents_text.append(doc["extracted_text"])
                continue

            file_path = doc.get("file_path", "")
            mime_type = doc.get("mime_type", "application/pdf")

            if file_path:
                text = await ai.extract_text_from_document(file_path, mime_type)
                documents_text.append(text)

                # Save extracted text back to document
                async with get_db() as db:
                    doc_table, doc_rid = split_record_id(str(doc["id"]))
                    await db.query(
                        "UPDATE type::thing($doc_table, $doc_rid) SET "
                        "extracted_text = $text, "
                        "processing_status = 'completed'",
                        {"doc_table": doc_table, "doc_rid": doc_rid, "text": text},
                    )

        # If no documents found, still generate with mock/default
        if not documents_text:
            documents_text = ["No brand documents uploaded yet. Generate default brand profile."]

        # Small delay to make the processing feel real in mock mode
        if ai.mock_mode:
            await asyncio.sleep(2)

        # Step 4: Analyze brand profile
        profile_data = await ai.analyze_brand(documents_text)

        # Step 5: Extract brand elements
        elements_data = await ai.extract_brand_elements(documents_text)

        # Step 6: Update brand_profile with analysis results
        profile_table, profile_rid = split_record_id(profile_id)
        async with get_db() as db:
            await db.query(
                "UPDATE type::thing($profile_table, $profile_rid) SET "
                "mission = $mission, "
                "vision = $vision, "
                "values = $values, "
                "personality = $personality, "
                "tone_of_voice = $tone_of_voice, "
                "do_list = $do_list, "
                "dont_list = $dont_list, "
                "target_audience = $target_audience, "
                "key_messages = $key_messages, "
                "status = 'completed'",
                {
                    "profile_table": profile_table,
                    "profile_rid": profile_rid,
                    "mission": profile_data.get("mission", ""),
                    "vision": profile_data.get("vision", ""),
                    "values": profile_data.get("values", []),
                    "personality": profile_data.get("personality", ""),
                    "tone_of_voice": profile_data.get("tone_of_voice", ""),
                    "do_list": profile_data.get("do_list", []),
                    "dont_list": profile_data.get("dont_list", []),
                    "target_audience": profile_data.get("target_audience", ""),
                    "key_messages": profile_data.get("key_messages", []),
                },
            )

        # Step 7: Create brand_element records
        # First, clear old elements for this brand
        async with get_db() as db:
            await db.query(
                "DELETE brand_element WHERE brand = type::thing($brand_table, $brand_rid)",
                {"brand_table": brand_table, "brand_rid": brand_rid},
            )

            for element in elements_data:
                await db.query(
                    "CREATE brand_element CONTENT {"
                    "  brand: type::thing($brand_table, $brand_rid),"
                    "  element_type: $element_type,"
                    "  name: $name,"
                    "  value: $value,"
                    "  description: $description,"
                    "  confidence: $confidence"
                    "}",
                    {
                        "brand_table": brand_table,
                        "brand_rid": brand_rid,
                        "element_type": element.get("element_type", "color"),
                        "name": element.get("name", "Unknown"),
                        "value": element.get("value", ""),
                        "description": element.get("description", ""),
                        "confidence": float(element.get("confidence", 0.8)),
                    },
                )

        print(f"[Brain] Successfully generated brain for brand {brand_id}")

    except Exception as e:
        print(f"[Brain] Generation failed for brand {brand_id}: {e}")
        # Update status to failed
        if profile_id:
            try:
                fail_table, fail_rid = split_record_id(profile_id)
                async with get_db() as db:
                    await db.query(
                        "UPDATE type::thing($fail_table, $fail_rid) SET status = 'failed'",
                        {"fail_table": fail_table, "fail_rid": fail_rid},
                    )
            except Exception as update_err:
                print(f"[Brain] Failed to update status: {update_err}")
        raise


async def get_brain_status(brand_id: str) -> str:
    """Get the status of the latest brand_profile for this brand."""
    brand_table, brand_rid = split_record_id(brand_id)
    result = await query(
        "SELECT * FROM brand_profile "
        "WHERE brand = type::thing($brand_table, $brand_rid) "
        "ORDER BY created_at DESC LIMIT 1",
        {"brand_table": brand_table, "brand_rid": brand_rid},
    )
    if result and isinstance(result[0], list) and result[0]:
        return result[0][0].get("status", "pending")
    if result and isinstance(result[0], dict):
        return result[0].get("status", "pending")
    return "pending"


async def get_brand_profile(brand_id: str) -> dict | None:
    """Get the latest completed brand_profile for this brand."""
    brand_table, brand_rid = split_record_id(brand_id)
    result = await query(
        "SELECT * FROM brand_profile "
        "WHERE brand = type::thing($brand_table, $brand_rid) AND status = 'completed' "
        "ORDER BY created_at DESC LIMIT 1",
        {"brand_table": brand_table, "brand_rid": brand_rid},
    )
    if result and isinstance(result[0], list) and result[0]:
        return result[0][0]
    if result and isinstance(result[0], dict) and result[0].get("status"):
        return result[0]
    return None


async def get_brand_elements(brand_id: str) -> list[dict]:
    """Get all brand_elements for this brand."""
    brand_table, brand_rid = split_record_id(brand_id)
    result = await query(
        "SELECT * FROM brand_element WHERE brand = type::thing($brand_table, $brand_rid) ORDER BY element_type, name",
        {"brand_table": brand_table, "brand_rid": brand_rid},
    )
    if result and isinstance(result[0], list):
        return result[0]
    if result and isinstance(result[0], dict):
        # SurrealDB returned flat list of dicts — return all, not just first
        return [r for r in result if isinstance(r, dict)]
    return []
