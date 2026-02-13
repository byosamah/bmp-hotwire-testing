"""
SurrealDB connection — fresh connection per request.

CRITICAL: Never use singleton/pooled connections with SurrealDB + FastAPI.
WebSocket state confusion causes "No iterator has been found" errors.
Always create fresh connections per request using the get_db() context manager.

NOTE: surrealdb SDK 1.0+ requires explicit connect() call after instantiation.
"""
from surrealdb import AsyncSurreal
from contextlib import asynccontextmanager
from typing import AsyncGenerator
from app.config import get_settings


def split_record_id(record_id: str) -> tuple[str, str]:
    """Split 'table:record_id' into (table, rid) for type::thing().

    SurrealDB TYPE record<table> fields require type::thing(table, id)
    when passing record IDs as string parameters in queries.
    Passing raw strings like 'organization:abc' does NOT auto-cast.
    """
    parts = str(record_id).split(":", 1)
    return (parts[0], parts[1]) if len(parts) > 1 else ("", str(record_id))


async def connect_db():
    """Create a fresh SurrealDB connection (v1.0+ API)."""
    settings = get_settings()
    db = AsyncSurreal(settings.surreal_url)
    await db.connect()
    await db.signin({
        "username": settings.surreal_username,
        "password": settings.surreal_password,
    })
    await db.use(settings.surreal_namespace, settings.surreal_database)
    return db


@asynccontextmanager
async def get_db():
    """
    Context manager — FRESH connection per request.

    Usage:
        async with get_db() as db:
            result = await db.select("brand")
    """
    db = await connect_db()
    try:
        yield db
    except Exception as e:
        print(f"[SurrealDB] Error: {e}")
        raise
    finally:
        await db.close()


async def query(sql: str, vars: dict = None) -> list:
    """Execute a query with a fresh connection. Normalizes whitespace."""
    async with get_db() as db:
        sql = " ".join(sql.split())
        result = await db.query(sql, vars or {})
        if isinstance(result, str):
            print(f"[SurrealDB] Error: {result[:200]}")
            return []
        return result if isinstance(result, list) else []


def _split_statements(sql: str) -> list[str]:
    """Split SQL on ';' but respect brace nesting (for AUTHENTICATE blocks)."""
    statements = []
    current = []
    depth = 0
    for char in sql:
        if char == '{':
            depth += 1
            current.append(char)
        elif char == '}':
            depth -= 1
            current.append(char)
        elif char == ';' and depth == 0:
            stmt = ''.join(current).strip()
            if stmt:
                statements.append(stmt)
            current = []
        else:
            current.append(char)
    # Remaining text
    stmt = ''.join(current).strip()
    if stmt:
        statements.append(stmt)
    return statements


async def init_schema():
    """Initialize database schema from schema.surql file."""
    from pathlib import Path
    schema_path = Path(__file__).parent / "schema.surql"
    if not schema_path.exists():
        print("[SurrealDB] No schema.surql found, skipping init")
        return

    schema_sql = schema_path.read_text()
    async with get_db() as db:
        for statement in _split_statements(schema_sql):
            if not statement.startswith("--"):
                try:
                    await db.query(statement + ";")
                except Exception as e:
                    if "already exists" not in str(e).lower():
                        print(f"[SurrealDB] Schema error: {e}")
    print("[SurrealDB] Schema initialized")
