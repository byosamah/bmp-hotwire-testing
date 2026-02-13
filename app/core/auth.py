"""
Core auth logic — signup, login, create org, add member.
Uses SurrealDB's DEFINE ACCESS for argon2 password hashing.
"""
import json
import base64
from surrealdb import AsyncSurreal
from app.config import get_settings
from app.database.connection import get_db, query, split_record_id
from app.core.error_handling import AppError, ErrorType, validation_error, duplicate_error
from slugify import slugify


def _decode_jwt_id(token: str) -> str:
    """Extract user ID from SurrealDB JWT token."""
    payload = token.split('.')[1]
    # Add padding
    payload += '=' * (4 - len(payload) % 4)
    data = json.loads(base64.urlsafe_b64decode(payload))
    return str(data.get('ID', ''))


async def signup(email: str, password: str, name: str) -> dict | AppError:
    """Create a new user via SurrealDB DEFINE ACCESS signup."""
    settings = get_settings()
    db = AsyncSurreal(settings.surreal_url)
    try:
        await db.connect()
        await db.use(settings.surreal_namespace, settings.surreal_database)
        token = await db.signup({
            "namespace": settings.surreal_namespace,
            "database": settings.surreal_database,
            "access": "account",
            "variables": {
                "email": email,
                "password": password,
                "name": name,
            },
        })
        # SDK v1.0+ doesn't expose $auth after signup — decode JWT for ID
        user_id = _decode_jwt_id(token)
        return {
            "id": user_id,
            "email": email,
            "name": name,
            "token": token,
        }
    except Exception as e:
        error_msg = str(e).lower()
        if "unique" in error_msg or "already exists" in error_msg or "duplicate" in error_msg:
            return duplicate_error("User", "email", email)
        return AppError(
            error_type=ErrorType.DATABASE,
            message=f"Signup failed: {e}",
            suggestion="Check your input and try again",
        )
    finally:
        await db.close()


async def login(email: str, password: str) -> dict | AppError:
    """Authenticate user via SurrealDB DEFINE ACCESS signin."""
    settings = get_settings()
    db = AsyncSurreal(settings.surreal_url)
    try:
        await db.connect()
        await db.use(settings.surreal_namespace, settings.surreal_database)
        token = await db.signin({
            "namespace": settings.surreal_namespace,
            "database": settings.surreal_database,
            "access": "account",
            "variables": {
                "email": email,
                "password": password,
            },
        })
        # Decode JWT for user ID, then fetch name via root connection
        user_id = _decode_jwt_id(token)
        result = await query(
            "SELECT name, email FROM user WHERE id = type::thing('user', $uid)",
            {"uid": user_id.replace("user:", "")},
        )
        if result and isinstance(result[0], dict):
            return {
                "id": user_id,
                "email": result[0].get("email", email),
                "name": result[0].get("name", ""),
                "token": token,
            }
        # Fallback — we at least have email from form
        return {
            "id": user_id,
            "email": email,
            "name": "",
            "token": token,
        }
    except Exception:
        return AppError(
            error_type=ErrorType.VALIDATION,
            message="Invalid email or password",
            suggestion="Check your credentials and try again",
        )
    finally:
        await db.close()


async def create_organization(name: str, user_id: str) -> dict | AppError:
    """Create org and make user the owner."""
    slug = slugify(name)
    async with get_db() as db:
        # Check for duplicate slug
        existing = await db.query(
            "SELECT * FROM organization WHERE slug = $slug",
            {"slug": slug},
        )
        if existing and existing[0]:
            return duplicate_error("Organization", "slug", slug)

        # Create org
        result = await db.query(
            "CREATE organization CONTENT { name: $name, slug: $slug }",
            {"name": name, "slug": slug},
        )
        org = result[0] if isinstance(result[0], dict) else result[0][0]
        org_id = str(org["id"])

        # Create owner membership
        user_table, user_rid = split_record_id(user_id)
        org_table, org_rid = split_record_id(org_id)
        await db.query(
            "CREATE membership CONTENT { user: type::thing($user_table, $user_rid), org: type::thing($org_table, $org_rid), role: 'owner' }",
            {"user_table": user_table, "user_rid": user_rid, "org_table": org_table, "org_rid": org_rid},
        )

        return {
            "id": org_id,
            "name": org["name"],
            "slug": org["slug"],
        }


async def get_user_orgs(user_id: str) -> list:
    """Get all organizations a user belongs to."""
    user_table, user_rid = split_record_id(user_id)
    result = await query(
        "SELECT org.* FROM membership WHERE user = type::thing($user_table, $user_rid)",
        {"user_table": user_table, "user_rid": user_rid},
    )
    if result and isinstance(result[0], list):
        return result[0]
    return result if result else []


async def add_member(org_id: str, email: str, role: str = "member") -> dict | AppError:
    """Add a user to an organization by email."""
    if role not in ("owner", "admin", "member", "viewer"):
        return validation_error("Invalid role", "role")

    async with get_db() as db:
        # Find user by email
        users = await db.query(
            "SELECT * FROM user WHERE email = $email",
            {"email": email},
        )
        if not users or not users[0]:
            return AppError(
                error_type=ErrorType.NOT_FOUND,
                message=f"No user found with email '{email}'",
                suggestion="Make sure the user has signed up first",
            )
        user = users[0] if isinstance(users[0], dict) else users[0][0]

        # Create membership
        try:
            member_user_table, member_user_rid = split_record_id(str(user["id"]))
            member_org_table, member_org_rid = split_record_id(org_id)
            await db.query(
                "CREATE membership CONTENT { user: type::thing($user_table, $user_rid), org: type::thing($org_table, $org_rid), role: $role }",
                {"user_table": member_user_table, "user_rid": member_user_rid, "org_table": member_org_table, "org_rid": member_org_rid, "role": role},
            )
            return {"user_id": str(user["id"]), "org_id": org_id, "role": role}
        except Exception as e:
            if "unique" in str(e).lower():
                return duplicate_error("Membership", "user+org", email)
            raise
