from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    APP_NAME: str = "Infera"
    APP_VERSION: str = "0.1.0"
    APP_ENV: Literal["development", "testing", "production"] = "development"

    DEBUG: bool = False

    CORS_ORIGINS: list[str] = ["http://localhost:5173"]

    DATABASE_URL: str

    SUPABASE_URL: str | None = None
    SUPABASE_ANON_KEY: str | None = None
    SUPABASE_JWT_SECRET: str | None = None
    SUPABASE_JWT_AUDIENCE: str = "authenticated"
    SUPABASE_SERVICE_ROLE_KEY: SecretStr | None = None
    SUPABASE_DOCUMENT_BUCKET: str = "infera-documents"
    DOCUMENTS_MAX_FILE_SIZE_BYTES: int = Field(default=20 * 1024 * 1024, ge=1)
    DOCUMENTS_MAX_BATCH_FILES: int = Field(default=10, ge=1)
    DOCUMENTS_MAX_BATCH_SIZE_BYTES: int = Field(default=100 * 1024 * 1024, ge=1)

    FRONTEND_BASE_URL: AnyHttpUrl = "http://localhost:5173"
    ORGANIZATION_INVITATION_EXPIRATION_HOURS: int = Field(default=72, ge=1, le=720)

    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 2
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
