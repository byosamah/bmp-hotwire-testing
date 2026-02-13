"""
AI Client -- the brain behind the Brand Brain.
Supports: Gemini Flash (PDF/image extraction), Claude Opus (brand analysis), Mock mode.

When no API keys are configured, returns realistic mock data so the UI
works end-to-end without burning a single token. You're welcome.
"""
import json
import random
import base64
from pathlib import Path
from app.config import get_settings


class AIClient:
    """Dual-model AI client with graceful mock fallback."""

    def __init__(self):
        self.settings = get_settings()

    @property
    def mock_mode(self) -> bool:
        return self.settings.mock_mode

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def extract_text_from_document(self, file_path: str, mime_type: str) -> str:
        """Extract text from PDF/image using Gemini Flash or mock."""
        if self.mock_mode:
            return self._mock_extract_text(file_path)
        # Prefer Gemini for multimodal extraction
        if self.settings.gemini_api_key:
            try:
                return await self._gemini_extract(file_path, mime_type)
            except Exception as e:
                print(f"[AIClient] Gemini extraction failed: {e}")
        # Fallback to Claude if only Anthropic key
        if self.settings.anthropic_api_key:
            try:
                return await self._claude_extract(file_path, mime_type)
            except Exception as e:
                print(f"[AIClient] Claude extraction failed: {e}")
        return self._mock_extract_text(file_path)

    async def analyze_brand(self, documents_text: list[str]) -> dict:
        """Analyze brand documents and generate a brand profile."""
        if self.mock_mode:
            return self._mock_brand_analysis()
        if self.settings.anthropic_api_key:
            try:
                return await self._claude_analyze_brand(documents_text)
            except Exception as e:
                print(f"[AIClient] Claude brand analysis failed: {e}")
        if self.settings.gemini_api_key:
            try:
                return await self._gemini_analyze_brand(documents_text)
            except Exception as e:
                print(f"[AIClient] Gemini brand analysis failed: {e}")
        return self._mock_brand_analysis()

    async def extract_brand_elements(self, documents_text: list[str]) -> list[dict]:
        """Extract brand elements (colors, fonts, etc.) from documents."""
        if self.mock_mode:
            return self._mock_brand_elements()
        if self.settings.anthropic_api_key:
            try:
                return await self._claude_extract_elements(documents_text)
            except Exception as e:
                print(f"[AIClient] Claude element extraction failed: {e}")
        if self.settings.gemini_api_key:
            try:
                return await self._gemini_extract_elements(documents_text)
            except Exception as e:
                print(f"[AIClient] Gemini element extraction failed: {e}")
        return self._mock_brand_elements()

    async def check_alignment(
        self,
        content: str,
        brand_profile: dict,
        brand_elements: list[dict],
        content_type: str = "text",
    ) -> dict:
        """Check content alignment with brand guidelines."""
        if self.mock_mode:
            return self._mock_alignment_check(content_type)
        if self.settings.anthropic_api_key:
            try:
                return await self._claude_check_alignment(
                    content, brand_profile, brand_elements, content_type
                )
            except Exception as e:
                print(f"[AIClient] Claude alignment check failed: {e}")
        return self._mock_alignment_check(content_type)

    # ------------------------------------------------------------------
    # Real AI implementations
    # ------------------------------------------------------------------

    async def _gemini_extract(self, file_path: str, mime_type: str) -> str:
        """Extract text via Google Gemini Flash (multimodal)."""
        from google import genai

        client = genai.Client(api_key=self.settings.gemini_api_key)

        file_bytes = Path(file_path).read_bytes()
        encoded = base64.standard_b64encode(file_bytes).decode("utf-8")

        response = client.models.generate_content(
            model="gemini-3-flash-preview",
            contents=[
                {
                    "parts": [
                        {
                            "inline_data": {
                                "mime_type": mime_type,
                                "data": encoded,
                            }
                        },
                        {
                            "text": (
                                "Extract ALL text content from this document. "
                                "Include headings, body text, captions, labels, "
                                "and any text visible in images or diagrams. "
                                "Preserve the document structure with clear section breaks. "
                                "Return only the extracted text, no commentary."
                            )
                        },
                    ]
                }
            ],
        )
        return response.text

    async def _gemini_analyze_brand(self, documents_text: list[str]) -> dict:
        """Analyze brand documents with Gemini and return structured profile."""
        from google import genai

        client = genai.Client(api_key=self.settings.gemini_api_key)
        combined_text = "\n\n---DOCUMENT BREAK---\n\n".join(documents_text)

        response = client.models.generate_content(
            model="gemini-3-flash-preview",
            contents=(
                "You are a brand strategist AI. Analyze the provided brand documents "
                "and extract a comprehensive brand profile. Return ONLY valid JSON with "
                "these exact keys: mission, vision, values (array of strings), "
                "personality (string), tone_of_voice (string), do_list (array of strings), "
                "dont_list (array of strings), target_audience (string), "
                "key_messages (array of strings). "
                "If a field cannot be determined from the documents, make a reasonable "
                "inference based on the available context. Every field must have a value.\n\n"
                "Analyze these brand documents and generate a complete "
                f"brand profile:\n\n{combined_text}"
            ),
        )
        return self._parse_json_response(response.text)

    async def _gemini_extract_elements(self, documents_text: list[str]) -> list[dict]:
        """Extract brand elements (colors, fonts, etc.) with Gemini."""
        from google import genai

        client = genai.Client(api_key=self.settings.gemini_api_key)
        combined_text = "\n\n---DOCUMENT BREAK---\n\n".join(documents_text)

        response = client.models.generate_content(
            model="gemini-3-flash-preview",
            contents=(
                "You are a brand design analyst. Extract brand elements from the "
                "provided documents. Return ONLY a JSON array of objects, each with: "
                "element_type (one of: color, font, logo_usage, imagery_style), "
                "name (string), value (string - hex for colors, font name for fonts, "
                "rule text for others), description (string), "
                "confidence (float 0.0-1.0). "
                "Extract: all brand colors with hex values, fonts with usage context, "
                "logo usage rules, and imagery style guidelines.\n\n"
                "Extract all brand elements (colors, fonts, logo rules, "
                f"imagery style) from these documents:\n\n{combined_text}"
            ),
        )
        result = self._parse_json_response(response.text)
        return result if isinstance(result, list) else []

    async def _claude_extract(self, file_path: str, mime_type: str) -> str:
        """Extract text via Claude (fallback for PDFs/images)."""
        import anthropic

        client = anthropic.Anthropic(api_key=self.settings.anthropic_api_key)
        file_bytes = Path(file_path).read_bytes()
        encoded = base64.standard_b64encode(file_bytes).decode("utf-8")

        # Claude supports images natively; for PDFs use document type
        if mime_type == "application/pdf":
            content_block = {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": mime_type,
                    "data": encoded,
                },
            }
        else:
            content_block = {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": mime_type,
                    "data": encoded,
                },
            }

        message = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=4096,
            messages=[
                {
                    "role": "user",
                    "content": [
                        content_block,
                        {
                            "type": "text",
                            "text": (
                                "Extract ALL text content from this document. "
                                "Include headings, body text, captions, labels, "
                                "and any text visible in images or diagrams. "
                                "Preserve the document structure. "
                                "Return only the extracted text."
                            ),
                        },
                    ],
                }
            ],
        )
        return message.content[0].text

    async def _claude_analyze_brand(self, documents_text: list[str]) -> dict:
        """Analyze brand documents with Claude and return structured profile."""
        import anthropic

        client = anthropic.Anthropic(api_key=self.settings.anthropic_api_key)

        combined_text = "\n\n---DOCUMENT BREAK---\n\n".join(documents_text)

        message = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=4096,
            system=(
                "You are a brand strategist AI. Analyze the provided brand documents "
                "and extract a comprehensive brand profile. Return ONLY valid JSON with "
                "these exact keys: mission, vision, values (array of strings), "
                "personality (string), tone_of_voice (string), do_list (array of strings), "
                "dont_list (array of strings), target_audience (string), "
                "key_messages (array of strings). "
                "If a field cannot be determined from the documents, make a reasonable "
                "inference based on the available context. Every field must have a value."
            ),
            messages=[
                {
                    "role": "user",
                    "content": (
                        "Analyze these brand documents and generate a complete "
                        f"brand profile:\n\n{combined_text}"
                    ),
                }
            ],
        )

        response_text = message.content[0].text
        # Try to parse JSON from response (Claude sometimes wraps in markdown)
        return self._parse_json_response(response_text)

    async def _claude_extract_elements(self, documents_text: list[str]) -> list[dict]:
        """Extract brand elements (colors, fonts, etc.) with Claude."""
        import anthropic

        client = anthropic.Anthropic(api_key=self.settings.anthropic_api_key)

        combined_text = "\n\n---DOCUMENT BREAK---\n\n".join(documents_text)

        message = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=4096,
            system=(
                "You are a brand design analyst. Extract brand elements from the "
                "provided documents. Return ONLY a JSON array of objects, each with: "
                "element_type (one of: color, font, logo_usage, imagery_style), "
                "name (string), value (string - hex for colors, font name for fonts, "
                "rule text for others), description (string), "
                "confidence (float 0.0-1.0). "
                "Extract: all brand colors with hex values, fonts with usage context, "
                "logo usage rules, and imagery style guidelines."
            ),
            messages=[
                {
                    "role": "user",
                    "content": (
                        "Extract all brand elements (colors, fonts, logo rules, "
                        f"imagery style) from these documents:\n\n{combined_text}"
                    ),
                }
            ],
        )

        response_text = message.content[0].text
        result = self._parse_json_response(response_text)
        return result if isinstance(result, list) else []

    async def _claude_check_alignment(
        self,
        content: str,
        brand_profile: dict,
        brand_elements: list[dict],
        content_type: str = "text",
    ) -> dict:
        """Check content alignment with Claude."""
        import anthropic

        client = anthropic.Anthropic(api_key=self.settings.anthropic_api_key)

        brand_context = json.dumps(brand_profile, indent=2)
        elements_context = json.dumps(brand_elements, indent=2)

        if content_type == "text":
            system_prompt = (
                "You are a brand alignment checker. Given a brand profile, brand elements, "
                "and TEXT content to check, evaluate how well the content aligns with the brand. "
                "IMPORTANT: This is TEXT-ONLY content (e.g. a caption, email, social post). "
                "Do NOT evaluate visual aspects — there are no visuals to assess. "
                "Focus ONLY on tone and message alignment. "
                "Return ONLY valid JSON with: "
                "score_overall (int 0-100, average of tone and message), "
                "score_tone (int 0-100), score_message (int 0-100), "
                "verdict (string: 'pass' if overall>=80, 'needs_work' if >=60, 'fail' otherwise), "
                "recommendations (array of objects with: category (tone|message|general), "
                "severity (critical|suggestion|praise), title (string), "
                "description (string), example (optional string)). "
                "Do NOT include score_visual or visual category recommendations."
            )
        else:
            system_prompt = (
                "You are a brand alignment checker. Given a brand profile, brand elements, "
                "and content to check, evaluate how well the content aligns with the brand. "
                "This content includes visual elements (file/image/design). "
                "Return ONLY valid JSON with: "
                "score_overall (int 0-100), score_tone (int 0-100), "
                "score_visual (int 0-100), score_message (int 0-100), "
                "verdict (string: 'pass' if overall>=80, 'needs_work' if >=60, 'fail' otherwise), "
                "recommendations (array of objects with: category (tone|visual|message|general), "
                "severity (critical|suggestion|praise), title (string), "
                "description (string), example (optional string))."
            )

        message = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=4096,
            system=system_prompt,
            messages=[
                {
                    "role": "user",
                    "content": (
                        f"Brand Profile:\n{brand_context}\n\n"
                        f"Brand Elements:\n{elements_context}\n\n"
                        f"Content to Check:\n{content}\n\n"
                        "Evaluate this content against the brand guidelines."
                    ),
                }
            ],
        )

        response_text = message.content[0].text
        return self._parse_json_response(response_text)

    # ------------------------------------------------------------------
    # JSON parsing helper
    # ------------------------------------------------------------------

    def _parse_json_response(self, text: str) -> dict | list:
        """Parse JSON from AI response, handling markdown code blocks."""
        # Strip markdown code fences if present
        cleaned = text.strip()
        if cleaned.startswith("```"):
            # Remove first line (```json or ```) and last line (```)
            lines = cleaned.split("\n")
            cleaned = "\n".join(lines[1:-1])
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            # Try to find JSON object/array in the text
            for start_char, end_char in [("{", "}"), ("[", "]")]:
                start = text.find(start_char)
                end = text.rfind(end_char)
                if start != -1 and end != -1 and end > start:
                    try:
                        return json.loads(text[start : end + 1])
                    except json.JSONDecodeError:
                        continue
            print(f"[AIClient] Failed to parse JSON response: {text[:200]}")
            return {}

    # ------------------------------------------------------------------
    # Mock implementations -- realistic data for UI development
    # ------------------------------------------------------------------

    def _mock_extract_text(self, file_path: str) -> str:
        """Return realistic mock extracted text."""
        filename = Path(file_path).name.lower()
        if "visual" in filename or "style" in filename or "design" in filename:
            return self._mock_visual_guidelines_text()
        if "tone" in filename or "voice" in filename or "copy" in filename:
            return self._mock_tone_guidelines_text()
        return self._mock_brand_guidelines_text()

    def _mock_brand_guidelines_text(self) -> str:
        return """
BRAND GUIDELINES - NEXUS CREATIVE CO.
Version 3.2 | Last Updated Q4 2025

1. BRAND OVERVIEW
Our mission is to empower businesses with consistent, authentic brand experiences
that build lasting trust. We believe every touchpoint is an opportunity to
reinforce who we are.

Our vision: A world where every brand touchpoint tells a cohesive story.

2. CORE VALUES
- Authenticity: We are genuine in every interaction
- Consistency: Same brand, every time, everywhere
- Innovation: We push boundaries while staying true to our roots
- Trust: Earned through transparency and reliability
- Clarity: Complex ideas, simply communicated

3. BRAND PERSONALITY
Professional yet approachable. Confident without being arrogant. Modern but timeless.
Think of us as the trusted advisor who also happens to be great at dinner parties.

4. TARGET AUDIENCE
Marketing managers and brand directors at mid-size companies (50-500 employees)
who struggle with maintaining brand consistency across teams and channels.

5. KEY MESSAGES
- Brand consistency builds trust
- Every touchpoint matters
- Simplicity is the ultimate sophistication

6. COLOR PALETTE
Primary: Deep Navy #1B2B4B
Secondary: Coral Sunset #FF6B5A
Accent: Mint Fresh #3ECDA5
Neutral Light: Cloud White #F8F9FA
Neutral Dark: Charcoal #2D3436

7. TYPOGRAPHY
Headings: Inter (Bold, 700)
Body: Inter (Regular, 400)
Accent/Quotes: Playfair Display (Italic)

8. LOGO USAGE
- Minimum clear space: 2x the height of the logomark
- Never stretch, rotate, or recolor the logo
- Use the reversed (white) version on dark backgrounds
"""

    def _mock_visual_guidelines_text(self) -> str:
        return """
VISUAL IDENTITY STANDARDS

COLOR SYSTEM
Our color palette conveys trust and energy in equal measure.

Primary palette:
- Deep Navy #1B2B4B -- used for headers, primary text, key UI elements
- Coral Sunset #FF6B5A -- call-to-action buttons, highlights, energy moments

Secondary palette:
- Mint Fresh #3ECDA5 -- success states, positive indicators, accents
- Cloud White #F8F9FA -- backgrounds, cards, breathing room
- Charcoal #2D3436 -- body text, secondary elements

TYPOGRAPHY
Our type system is built on clarity and hierarchy.

Inter (Google Fonts)
- Headings: Bold 700, tracking -0.02em
- Subheadings: SemiBold 600
- Body: Regular 400, line-height 1.6
- Captions: Regular 400, 14px

Playfair Display (Google Fonts)
- Pull quotes and editorial moments only
- Italic weight, used sparingly for elegance

IMAGERY STYLE
- Photography: bright, natural light, authentic moments
- Avoid: stock photo cliches, overly posed shots
- Illustrations: clean line art, brand colors only
- Icons: 2px stroke, rounded caps, consistent 24px grid
"""

    def _mock_tone_guidelines_text(self) -> str:
        return """
TONE OF VOICE GUIDE

OUR VOICE
Clear, warm, and authoritative. We speak as a knowledgeable friend --
never condescending, always helpful. We make complex ideas accessible
without dumbing them down.

DO:
- Use active voice ("We build" not "It is built by us")
- Lead with benefits, not features
- Keep sentences under 20 words when possible
- Use inclusive language (they/them, everyone, folks)
- Reference brand values naturally in messaging

DON'T:
- Use jargon without explanation
- Use passive voice when active works
- Make unsubstantiated claims ("the best" without proof)
- Use ALL CAPS for emphasis (use bold or italics instead)
- Use more than one exclamation mark per paragraph

BRAND VOICE EXAMPLES:
Instead of: "Our cutting-edge synergistic platform leverages AI"
Write: "Our platform uses AI to make your brand work smarter"

Instead of: "HUGE SALE!!! Don't miss out!!!"
Write: "Good news: everything is 30% off this week."
"""

    def _mock_brand_analysis(self) -> dict:
        """Return realistic mock brand profile analysis."""
        return {
            "mission": (
                "To empower businesses with consistent, authentic brand "
                "experiences that build lasting trust."
            ),
            "vision": "A world where every brand touchpoint tells a cohesive story.",
            "values": [
                "Authenticity",
                "Consistency",
                "Innovation",
                "Trust",
                "Clarity",
            ],
            "personality": (
                "Professional yet approachable. Confident without being arrogant. "
                "Modern but timeless."
            ),
            "tone_of_voice": (
                "Clear, warm, and authoritative. We speak as a knowledgeable "
                "friend -- never condescending, always helpful."
            ),
            "do_list": [
                "Use active voice",
                "Lead with benefits",
                "Keep sentences under 20 words",
                "Use inclusive language",
                "Reference brand values",
            ],
            "dont_list": [
                "Don't use jargon without explanation",
                "Don't use passive voice",
                "Don't make unsubstantiated claims",
                "Don't use all caps for emphasis",
                "Don't use more than one exclamation mark",
            ],
            "target_audience": (
                "Marketing managers and brand directors at mid-size companies "
                "(50-500 employees) who struggle with maintaining brand "
                "consistency across teams."
            ),
            "key_messages": [
                "Brand consistency builds trust",
                "Every touchpoint matters",
                "Simplicity is the ultimate sophistication",
            ],
        }

    def _mock_brand_elements(self) -> list[dict]:
        """Return realistic mock brand elements."""
        return [
            # Colors
            {
                "element_type": "color",
                "name": "Deep Navy",
                "value": "#1B2B4B",
                "description": "Primary brand color. Used for headers, primary text, and key UI elements.",
                "confidence": 0.95,
            },
            {
                "element_type": "color",
                "name": "Coral Sunset",
                "value": "#FF6B5A",
                "description": "Secondary color. Call-to-action buttons, highlights, and energy moments.",
                "confidence": 0.92,
            },
            {
                "element_type": "color",
                "name": "Mint Fresh",
                "value": "#3ECDA5",
                "description": "Accent color. Success states, positive indicators, and subtle accents.",
                "confidence": 0.90,
            },
            {
                "element_type": "color",
                "name": "Cloud White",
                "value": "#F8F9FA",
                "description": "Neutral light. Backgrounds, cards, and breathing room.",
                "confidence": 0.88,
            },
            {
                "element_type": "color",
                "name": "Charcoal",
                "value": "#2D3436",
                "description": "Neutral dark. Body text and secondary elements.",
                "confidence": 0.91,
            },
            # Fonts
            {
                "element_type": "font",
                "name": "Inter",
                "value": "Inter, sans-serif",
                "description": "Primary typeface. Bold 700 for headings, Regular 400 for body text. Clean and highly readable.",
                "confidence": 0.94,
            },
            {
                "element_type": "font",
                "name": "Playfair Display",
                "value": "Playfair Display, serif",
                "description": "Accent typeface. Italic weight only, used for pull quotes and editorial moments.",
                "confidence": 0.87,
            },
            # Logo usage
            {
                "element_type": "logo_usage",
                "name": "Minimum Clear Space",
                "value": "2x logomark height",
                "description": "Always maintain clear space around the logo equal to twice the height of the logomark.",
                "confidence": 0.96,
            },
            {
                "element_type": "logo_usage",
                "name": "Logo Integrity",
                "value": "No modifications",
                "description": "Never stretch, rotate, recolor, or add effects to the logo. Use provided files only.",
                "confidence": 0.97,
            },
            {
                "element_type": "logo_usage",
                "name": "Dark Background Usage",
                "value": "Reversed (white) version",
                "description": "Use the reversed white logo version on dark backgrounds. Never place the dark logo on low-contrast backgrounds.",
                "confidence": 0.93,
            },
            # Imagery style
            {
                "element_type": "imagery_style",
                "name": "Photography Direction",
                "value": "Bright, natural, authentic",
                "description": "Use bright, naturally-lit photography featuring authentic moments. Avoid stock photo cliches and overly posed shots.",
                "confidence": 0.89,
            },
            {
                "element_type": "imagery_style",
                "name": "Illustration Style",
                "value": "Clean line art, brand colors",
                "description": "Illustrations should use clean line art in brand colors only. Maintain consistent stroke weight and style.",
                "confidence": 0.85,
            },
            {
                "element_type": "imagery_style",
                "name": "Icon System",
                "value": "2px stroke, rounded, 24px grid",
                "description": "Icons use 2px stroke weight with rounded caps on a consistent 24px grid. Brand colors only.",
                "confidence": 0.86,
            },
        ]

    def _mock_alignment_check(self, content_type: str = "text") -> dict:
        """Return realistic mock alignment check results."""
        score_overall = random.randint(60, 95)
        score_tone = random.randint(50, 100)
        score_visual = random.randint(50, 100) if content_type != "text" else None
        score_message = random.randint(50, 100)

        if score_overall >= 80:
            verdict = "pass"
        elif score_overall >= 60:
            verdict = "needs_work"
        else:
            verdict = "fail"

        # Build a realistic set of recommendations
        all_recommendations = [
            {
                "category": "tone",
                "severity": "critical",
                "title": "Passive voice detected",
                "description": "Several sentences use passive voice, which conflicts with the brand's active, direct tone guidelines.",
                "example": 'Change "The report was generated by the system" to "The system generated the report"',
            },
            {
                "category": "tone",
                "severity": "suggestion",
                "title": "Sentence length could improve",
                "description": "A few sentences exceed the recommended 20-word limit. Consider breaking them into shorter, punchier statements.",
                "example": "Split compound sentences at natural break points for better readability.",
            },
            {
                "category": "message",
                "severity": "critical",
                "title": "Missing brand value reference",
                "description": "The content doesn't reference any core brand values. Weave in authenticity, consistency, or trust naturally.",
            },
            {
                "category": "message",
                "severity": "suggestion",
                "title": "Strengthen the opening hook",
                "description": "The first sentence could lead with a benefit rather than a feature description. Hook the reader with value.",
                "example": 'Instead of "Our platform offers...", try "Save hours every week with..."',
            },
            {
                "category": "visual",
                "severity": "suggestion",
                "title": "Consider visual hierarchy",
                "description": "The content could benefit from clearer section breaks and headers to improve scannability.",
            },
            {
                "category": "general",
                "severity": "praise",
                "title": "Strong brand voice consistency",
                "description": "The overall tone matches the brand's warm, authoritative voice well. The language feels approachable without being too casual.",
            },
            {
                "category": "general",
                "severity": "praise",
                "title": "Inclusive language",
                "description": "Good use of inclusive, welcoming language throughout. This aligns perfectly with brand guidelines.",
            },
            {
                "category": "tone",
                "severity": "suggestion",
                "title": "Reduce jargon usage",
                "description": "Some technical terms are used without explanation. The brand guidelines recommend making complex ideas accessible.",
                "example": 'Add a brief parenthetical: "ROI (return on investment)" on first use.',
            },
        ]

        # Pick 3-5 recommendations, always include at least one from each severity
        critical = [r for r in all_recommendations if r["severity"] == "critical"]
        suggestions = [r for r in all_recommendations if r["severity"] == "suggestion"]
        praises = [r for r in all_recommendations if r["severity"] == "praise"]

        recommendations = []
        if verdict != "pass" and critical:
            recommendations.append(random.choice(critical))
        recommendations.append(random.choice(suggestions))
        recommendations.append(random.choice(praises))
        # Add 1-2 more random ones
        remaining = [
            r
            for r in all_recommendations
            if r not in recommendations
        ]
        extra_count = random.randint(1, min(2, len(remaining)))
        recommendations.extend(random.sample(remaining, extra_count))

        return {
            "score_overall": score_overall,
            "score_tone": score_tone,
            "score_visual": score_visual,
            "score_message": score_message,
            "verdict": verdict,
            "recommendations": recommendations,
        }
