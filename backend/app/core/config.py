from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, model_validator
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

    INDEXING_MODEL_REVISION: str = "main"
    INDEXING_TOKENIZER_REVISION: str = "main"
    INDEXING_MODEL_CACHE_DIR: Path = Path.home() / ".cache" / "infera" / "models"
    INDEXING_DEVICE: Literal["cpu"] = "cpu"
    INDEXING_BATCH_SIZE: int = Field(default=32, ge=1, le=256)
    INDEXING_MAX_SEQUENCE_TOKENS: int = Field(default=256, ge=32, le=256)
    INDEXING_AUTO_ENABLED: bool = True
    INDEXING_POLL_INTERVAL_SECONDS: float = Field(default=2.0, gt=0, le=60)
    INDEXING_HEARTBEAT_INTERVAL_SECONDS: int = Field(default=15, ge=1, le=60)
    INDEXING_LEASE_TIMEOUT_SECONDS: int = Field(default=90, ge=10, le=3600)
    INDEXING_MAX_ATTEMPTS: int = Field(default=3, ge=1, le=3)
    INDEXING_PERSIST_BATCH_SIZE: int = Field(default=250, ge=1, le=2000)

    RETRIEVAL_MAX_QUERY_CHARACTERS: int = Field(default=4000, ge=1, le=20000)
    RETRIEVAL_EMBEDDING_CONCURRENCY: int = Field(default=2, ge=1, le=16)

    RAG_EXTERNAL_GENERATION_ENABLED: bool = False
    RAG_ALLOW_EXTERNAL_GENERATION_IN_DEVELOPMENT: bool = False
    RAG_LLM_PROVIDER: Literal["gemini"] = "gemini"
    RAG_LLM_MODEL: str | None = None
    RAG_LLM_API_KEY: SecretStr | None = None
    RAG_LLM_TEMPERATURE: float = Field(default=0.1, ge=0.0, le=2.0)
    RAG_LLM_MAX_OUTPUT_TOKENS: int = Field(default=1024, ge=64, le=8192)
    RAG_LLM_REQUEST_TIMEOUT_SECONDS: float = Field(default=45.0, gt=0, le=300)
    RAG_LLM_MAX_RETRIES: int = Field(default=2, ge=0, le=3)
    RAG_LLM_CONCURRENCY: int = Field(default=4, ge=1, le=32)
    RAG_CONTEXT_TOKEN_BUDGET: int = Field(default=8000, ge=512, le=32000)
    RAG_CONVERSATION_HISTORY_MESSAGES: int = Field(default=8, ge=0, le=40)
    RAG_MAX_MESSAGE_CHARACTERS: int = Field(default=4000, ge=1, le=20000)

    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 2
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    @model_validator(mode="after")
    def validate_indexing_lease(self):
        if (
            self.INDEXING_HEARTBEAT_INTERVAL_SECONDS
            >= self.INDEXING_LEASE_TIMEOUT_SECONDS
        ):
            raise ValueError(
                "INDEXING_HEARTBEAT_INTERVAL_SECONDS must be lower than "
                "INDEXING_LEASE_TIMEOUT_SECONDS"
            )
        return self

    @model_validator(mode="after")
    def validate_generation_configuration(self):
        if (
            self.APP_ENV == "development"
            and self.RAG_EXTERNAL_GENERATION_ENABLED
            and not self.RAG_ALLOW_EXTERNAL_GENERATION_IN_DEVELOPMENT
        ):
            raise ValueError(
                "External generation in development requires "
                "RAG_ALLOW_EXTERNAL_GENERATION_IN_DEVELOPMENT=true"
            )
        if self.RAG_EXTERNAL_GENERATION_ENABLED:
            if not self.RAG_LLM_MODEL or not self.RAG_LLM_MODEL.strip():
                raise ValueError(
                    "RAG_LLM_MODEL is required when external generation is enabled"
                )
            if (
                self.RAG_LLM_API_KEY is None
                or not self.RAG_LLM_API_KEY.get_secret_value()
            ):
                raise ValueError(
                    "RAG_LLM_API_KEY is required when external generation is enabled"
                )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
