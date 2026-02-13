"""
BMP Configuration — single source of truth for all settings.

Uses pydantic-style settings with dotenv fallback.
No pydantic dependency needed — we keep it simple.
"""
import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    # App
    app_name: str = os.getenv("APP_NAME", "BMP")
    secret_key: str = os.getenv("SECRET_KEY", "dev-secret-change-in-production")
    debug: bool = os.getenv("DEBUG", "true").lower() == "true"

    # SurrealDB
    surreal_url: str = os.getenv("SURREAL_URL", "ws://localhost:8000/rpc")
    surreal_username: str = os.getenv("SURREAL_USERNAME", "root")
    surreal_password: str = os.getenv("SURREAL_PASSWORD", "root")
    surreal_namespace: str = os.getenv("SURREAL_NAMESPACE", "bmp")
    surreal_database: str = os.getenv("SURREAL_DATABASE", "main")

    # AI Keys (empty = mock mode)
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    force_mock: bool = os.getenv("FORCE_MOCK", "").lower() in ("1", "true", "yes")

    # Uploads
    upload_dir: Path = BASE_DIR / os.getenv("UPLOAD_DIR", "uploads")
    max_upload_size_mb: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "50"))

    @property
    def mock_mode(self) -> bool:
        """True when FORCE_MOCK is set or no AI API keys are configured."""
        return self.force_mock or (not self.anthropic_api_key and not self.gemini_api_key)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024


# Singleton
_settings = None

def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
