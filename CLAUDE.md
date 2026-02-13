# BMP — Brand Management Platform

## Quick Start

```bash
# 1. Start SurrealDB (must be running before app)
surreal start --user root --pass root file:~/dev/bmp/data.db

# 2. Create .env (if missing — defaults work for dev)
cp .env.example .env

# 3. Start app (from project root)
.venv/bin/uvicorn app.main:app --reload --port 8001
```

- SurrealDB runs on port **8000** (ws://localhost:8000/rpc)
- App runs on port **8001** (http://localhost:8001)
- Mock mode auto-enabled when no API keys set — full feature parity

## Stack

| Layer | Tech |
|-------|------|
| Backend | FastAPI 0.115 + Uvicorn |
| Database | SurrealDB v2.6 (WebSocket) |
| Templates | Jinja2 + HTMX + Alpine.js |
| UI | DaisyUI v4 (Tailwind) |
| AI | Claude Opus 4.6 + Gemini 3 Flash (optional) |
| Session | Starlette SessionMiddleware (itsdangerous) |

## Architecture

```
app/
├── main.py              # Entry point, middleware, router registration
├── config.py            # Settings dataclass (from .env)
├── core/                # Business logic (no HTTP concerns)
│   ├── auth.py          # Signup/login/org creation
│   ├── brands.py        # Brand CRUD + dashboard stats
│   ├── documents.py     # File upload/management
│   ├── brain.py         # AI brand profile generation
│   ├── alignment.py     # Content alignment checking
│   ├── ai_client.py     # Claude + Gemini + mock fallbacks
│   ├── background.py    # asyncio task runner (in-memory)
│   └── error_handling.py
├── routes/              # HTMX-aware FastAPI routers
│   ├── auth.py          # /auth/*
│   ├── brands.py        # /brands/*
│   ├── documents.py     # /brands/{id}/documents/*
│   ├── brain.py         # /brands/{id}/brain/*
│   └── alignment.py     # /brands/{id}/check/*
├── database/
│   ├── connection.py    # Fresh-per-request connections
│   └── schema.surql     # 9-table schema (DEFINE ACCESS auth)
├── dependencies/
│   └── auth.py          # require_auth, require_org guards
├── middleware/
│   ├── csrf.py          # X-CSRF-Token validation
│   └── current_context.py
└── templates/
    ├── base.html
    ├── pages/           # Full page renders
    ├── partials/        # HTMX fragments (swapped in)
    └── components/      # Reusable UI atoms
```

## Database: 9 Tables

`organization` → `membership` → `user` (RBAC join)
`brand` → `brand_document` | `brand_profile` | `brand_element`
`content_check` → `content_recommendation`

Schema: `app/database/schema.surql`. Auto-applied on startup via `init_schema()`.
Auth: `DEFINE ACCESS account` with argon2 hashing, JWT tokens (15m), sessions (12h).

## Critical SurrealDB v2.6 Gotchas

### 1. UPDATE/DELETE with Record IDs

String parameters do NOT auto-cast to record IDs. **Silently matches 0 rows.**

```python
# WRONG — silently does nothing
await db.query("UPDATE $id SET status = 'active'", {"id": "brand:abc"})

# RIGHT — use type::thing()
from app.database.connection import split_record_id
table, rid = split_record_id("brand:abc")
await db.query(
    "UPDATE type::thing($table, $rid) SET status = 'active'",
    {"table": table, "rid": rid},
)
```

### 2. ORDER BY Must Appear in SELECT

```sql
-- WRONG: "Missing order idiom" error
SELECT status FROM brand WHERE org = $org ORDER BY created_at DESC

-- RIGHT: use SELECT * (or include the ORDER BY field)
SELECT * FROM brand WHERE org = $org ORDER BY created_at DESC
```

### 3. Fresh Connections Per Request

Never pool/singleton connections. WebSocket state confusion causes "No iterator found" errors.
Always use `async with get_db() as db:` — it creates + closes per call.

### 4. Multi-Record Queries Return Flat Lists

When a query returns **multiple records**, the Python driver returns a flat list `[dict1, dict2, ...]` not a nested list `[[dict1, dict2, ...]]`. Code that does `isinstance(result[0], dict)` must collect **all** dicts, not just the first.

```python
# WRONG — only returns first record
if result and isinstance(result[0], dict):
    return [result[0]]

# RIGHT — collect all dicts
if result and isinstance(result[0], dict):
    return [r for r in result if isinstance(r, dict)]
```

This bug was found in `brain.py:get_brand_elements()`, `alignment.py:get_check_result()`, and `alignment.py:list_checks()`.

## Jinja2 Gotchas

### Dict Method Name Collision

`profile.values` resolves to `dict.values()` method, not the `"values"` key.

```html
<!-- WRONG -->
{% for v in profile.values %}

<!-- RIGHT — bracket notation for keys that shadow dict methods -->
{% for v in profile['values'] %}
```

Same applies to: `.items`, `.keys`, `.get`, `.update`, `.pop`

### DaisyUI v4 `.tab-content`

DaisyUI sets `display: none` on `.tab-content` (for radio-button tabs).
Do NOT use `tab-content` as a custom class name — your content will be invisible.

## HTMX Patterns

All routes detect `request.headers.get("HX-Request")`:
- **True** → return a partial template (HTML fragment for swap)
- **False** → return full page render

Post-mutation redirects use `HX-Redirect` header:
```python
response = HTMLResponse("")
response.headers["HX-Redirect"] = f"/brands/{brand_id}"
return response
```

Tab loading uses `hx-trigger="click once"` — fires once per page load.

## Auth Flow

1. User signs up/in → SurrealDB returns JWT
2. Backend stores in session: `user` dict, `db_token`, `org` dict
3. Guards: `require_auth` (401 if no user), `require_org` (403 if no org)
4. HTMX auth failures return `HX-Redirect: /auth/login` header

## AI Client (app/core/ai_client.py)

Models: `gemini-3-flash-preview` (Gemini), `claude-opus-4-6` (Claude).

**Fallback chains:**
| Method | Primary | Fallback | Last Resort |
|--------|---------|----------|-------------|
| `extract_text_from_document()` | Gemini 3 Flash | Claude Opus | Mock |
| `analyze_brand()` | Claude Opus | Gemini 3 Flash | Mock |
| `extract_brand_elements()` | Claude Opus | Gemini 3 Flash | Mock |
| `check_alignment()` | Claude Opus | _(none)_ | Mock |

**Content-type-aware alignment scoring:**
- **Text-only** (captions, emails, posts): Evaluates **Tone + Message** only. Visual bar hidden in UI.
- **File/image** (designs, PDFs, images): Evaluates **Tone + Visual + Message**. All three bars shown.

Controlled by `content_type` param passed through `alignment.py` → `ai_client.py`. Template `score_card.html` conditionally renders Visual bar via `{% if check.content_type != 'text' and check.score_visual is not none %}`.

- **Mock mode**: returns realistic fake data with ~1.5s delay
- Mock auto-enables when `ANTHROPIC_API_KEY` + `GEMINI_API_KEY` both empty

## Error Handling Pattern

Business logic returns `dict | AppError` — never raises:
```python
from app.core.error_handling import AppError, not_found

result = await get_brand(brand_id)
if isinstance(result, AppError):
    # handle error (result.message, result.status_code)
```

## User Flow (Smoke Test Path)

1. `/auth/signup` → create account
2. `/onboarding` → create organization
3. `/brands/new` → create brand
4. `/brands/{id}` → brand detail (tabs: Overview, Documents, Brain, Check)
5. Documents tab → upload PDF/images
6. Brain tab → generate brand profile (AI or mock)
7. Check Content tab → paste text or upload file → get alignment score + recommendations

## Environment Variables

```env
SURREAL_URL=ws://localhost:8000/rpc   # SurrealDB WebSocket
SURREAL_USERNAME=root
SURREAL_PASSWORD=root
SURREAL_NAMESPACE=bmp
SURREAL_DATABASE=main
SECRET_KEY=...                         # Session signing
ANTHROPIC_API_KEY=                     # Optional (mock if empty)
GEMINI_API_KEY=                        # Optional (mock if empty)
UPLOAD_DIR=uploads                     # File storage path
MAX_UPLOAD_SIZE_MB=50
FORCE_MOCK=1                           # Force mock mode even with keys
```

Note: `python-dotenv` does NOT override existing shell env vars.

## Dev Tips

- **Restart uvicorn** after changing `.env` or `config.py` (not hot-reloaded)
- **Check `/tmp/bmp-uvicorn.log`** for tracebacks when using `--log-level info`
- **Background tasks** (`app/core/background.py`) are in-memory — lost on restart
- **File uploads** go to `uploads/brands/{brand_id}/` and `uploads/checks/`
- **No Pydantic** — uses plain dataclasses for settings
- **CSRF** checks `X-CSRF-Token` header (HTMX) or `csrf_token` form field

## Current Status (Feb 2026)

**Verified working (real AI, not mock):**
- Auth: signup, login, logout, session management
- Onboarding: org creation
- Brand CRUD: create, view, detail tabs
- Document upload: PDF/PNG/JPG/WEBP
- Brain generation: profile + elements extracted by Claude Opus from uploaded docs
- Content alignment — text: paste text → Tone + Message scores + recommendations
- Content alignment — file: upload image → Tone + Visual + Message scores + recommendations
- Recommendations: all records render (flat list bug fixed)
- CSRF protection: working for both HTMX and standard form submissions

**Bugs fixed during smoke test:**
1. SurrealDB flat list in `brain.py:get_brand_elements()` — only returned 1 element
2. SurrealDB flat list in `alignment.py:get_check_result()` — only returned 1 recommendation
3. SurrealDB flat list in `alignment.py:list_checks()` — only returned 1 check
4. Text-only checks showed irrelevant Visual scores — added content-type-aware scoring
5. Anthropic API key replaced (old key returned 401)

## Known Issues / Remaining Work

- **No Gemini fallback for `check_alignment()`** — only Claude → Mock. Other methods have dual fallback.
- **Dashboard stats** — not verified end-to-end
- **Brand edit/delete** — not tested
- **Multi-user / multi-org RBAC** — not tested (single user, single org only)
- **No automated tests** — all verification done manually via browser
- **`Pillow`** — installed for test image generation, may not be in `requirements.txt`
- **File upload "Skipping data after last boundary"** warning — cosmetic, uploads work correctly
