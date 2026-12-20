from dataclasses import dataclass
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    database_url: str = os.getenv("DATABASE_URL", "").strip()
    sqlite_path: Path = PROJECT_ROOT / "gtm_intelligence.db"
    hubspot_access_token: str = os.getenv("HUBSPOT_ACCESS_TOKEN", "").strip()
    slack_webhook_url: str = os.getenv("SLACK_WEBHOOK_URL", "").strip()
    cache_ttl_days: int = int(os.getenv("CACHE_TTL_DAYS", "30"))
    request_timeout_sec: int = int(os.getenv("REQUEST_TIMEOUT_SEC", "12"))
    max_chars_per_company: int = int(os.getenv("MAX_CHARS_PER_COMPANY", "4000"))

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith(("postgres://", "postgresql://"))


def get_settings() -> Settings:
    return Settings()
