"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class AppConfig(BaseSettings):
    """Runtime settings sourced exclusively from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = f"sqlite:///{(BASE_DIR / 'gymdesk.db').as_posix()}"
    jwt_secret: str = "dev-insecure-change-me-in-production"
    jwt_expire_hours: int = 24
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    backup_dir: str = str(BASE_DIR / "backups")
    upload_dir: str = str(BASE_DIR / "uploads")
    enable_scheduler: bool = True

    # Meta WhatsApp Cloud API environment variables (never persisted in DB)
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_business_account_id: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_graph_version: str = "v21.0"
    whatsapp_template_lang: str = "en"

    # Shared secret injected by the plain-HTTP VPS relay for Realtime RS9n /iclock/*
    biometric_relay_secret: str = ""


REQUIRED_WHATSAPP_ENV_VARS: tuple[tuple[str, str], ...] = (
    ("WHATSAPP_ACCESS_TOKEN", "whatsapp_access_token"),
    ("WHATSAPP_PHONE_NUMBER_ID", "whatsapp_phone_number_id"),
    ("WHATSAPP_BUSINESS_ACCOUNT_ID", "whatsapp_business_account_id"),
    ("WHATSAPP_VERIFY_TOKEN", "whatsapp_verify_token"),
    ("WHATSAPP_APP_SECRET", "whatsapp_app_secret"),
)


def get_missing_whatsapp_env_vars(cfg: AppConfig) -> list[str]:
    """Return the exact environment variable names required for API mode that are unset."""
    missing: list[str] = []
    for env_name, attr_name in REQUIRED_WHATSAPP_ENV_VARS:
        if not getattr(cfg, attr_name, "").strip():
            missing.append(env_name)
    return missing


@lru_cache
def get_config() -> AppConfig:
    """Return cached configuration instance."""
    return AppConfig()
