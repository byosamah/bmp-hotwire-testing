"""
Structured error handling with recovery suggestions.
Copied from hotwire-python-skill assets, adapted for BMP.
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class ErrorType(Enum):
    NOT_FOUND = "not_found"
    VALIDATION = "validation"
    DUPLICATE = "duplicate"
    DATABASE = "database"
    RATE_LIMIT = "rate_limit"
    TIMEOUT = "timeout"
    FILE_ERROR = "file_error"
    AI_ERROR = "ai_error"


@dataclass
class AppError:
    """Structured error with recovery suggestions."""
    error_type: ErrorType
    message: str
    suggestion: str = ""
    retry_allowed: bool = False
    context: dict = field(default_factory=dict)

    @property
    def status_code(self) -> int:
        return {
            ErrorType.NOT_FOUND: 404,
            ErrorType.VALIDATION: 422,
            ErrorType.DUPLICATE: 409,
            ErrorType.DATABASE: 500,
            ErrorType.RATE_LIMIT: 429,
            ErrorType.TIMEOUT: 504,
            ErrorType.FILE_ERROR: 400,
            ErrorType.AI_ERROR: 502,
        }.get(self.error_type, 500)

    def to_dict(self) -> dict:
        return {
            "error": self.error_type.value,
            "message": self.message,
            "suggestion": self.suggestion,
        }


def not_found(entity: str, identifier: str = "") -> AppError:
    id_text = f" '{identifier}'" if identifier else ""
    return AppError(
        error_type=ErrorType.NOT_FOUND,
        message=f"{entity}{id_text} not found",
        suggestion=f"Check the {entity.lower()} ID and try again",
    )


def validation_error(message: str, field: str = "") -> AppError:
    return AppError(
        error_type=ErrorType.VALIDATION,
        message=message,
        suggestion=f"Check the '{field}' field" if field else "Fix the input and retry",
    )


def duplicate_error(entity: str, field: str, value: str) -> AppError:
    return AppError(
        error_type=ErrorType.DUPLICATE,
        message=f"{entity} with {field} '{value}' already exists",
        suggestion="Use a different value or update the existing record",
    )
