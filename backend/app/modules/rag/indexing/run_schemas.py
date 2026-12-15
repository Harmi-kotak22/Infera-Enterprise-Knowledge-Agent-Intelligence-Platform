import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

RunStatus = Literal["PENDING", "PROCESSING", "READY", "FAILED", "CANCELLED"]
JobStatus = Literal["QUEUED", "RUNNING", "COMPLETED", "FAILED", "CANCELLED"]


class IndexingRunCreate(BaseModel):
    document_version_id: uuid.UUID
    configuration_id: uuid.UUID | None = None


class IndexingBatchCreate(BaseModel):
    document_version_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    configuration_id: uuid.UUID | None = None

    @field_validator("document_version_ids")
    @classmethod
    def unique_version_ids(cls, values: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(values)) != len(values):
            raise ValueError("Document version IDs must be unique")
        return values


class IndexingRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    document_version_id: uuid.UUID
    configuration_id: uuid.UUID
    configuration_snapshot: dict[str, Any]
    status: RunStatus
    current_stage: str | None
    total_pages: int
    extracted_pages: int
    total_chunks: int
    total_tokens: int
    total_embeddings: int
    download_duration_ms: int | None
    extraction_duration_ms: int | None
    preprocessing_duration_ms: int | None
    chunking_duration_ms: int | None
    embedding_duration_ms: int | None
    total_duration_ms: int | None
    model_revision: str | None
    tokenizer_revision: str | None
    error_code: str | None
    error_message: str | None
    requested_by: uuid.UUID
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class IndexingJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: JobStatus
    attempt_count: int
    max_attempts: int
    available_at: datetime
    last_error: str | None
    updated_at: datetime


class IndexingRunDetail(IndexingRunRead):
    job: IndexingJobRead


class IndexingRunPage(BaseModel):
    items: list[IndexingRunRead]
    page: int
    page_size: int
    total: int
    pages: int


class IndexingRunBatchRead(BaseModel):
    runs: list[IndexingRunDetail]
    reused: list[uuid.UUID]


class IndexingSummaryRead(BaseModel):
    run_counts: dict[str, int]
    job_counts: dict[str, int]
    pending_versions: int
    processing_versions: int
    ready_versions: int
    failed_versions: int


class IndexedPageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_version_id: uuid.UUID
    indexing_run_id: uuid.UUID
    page_number: int
    raw_text: str
    cleaned_text: str
    character_count: int
    token_count: int
    extraction_status: str
    extraction_metadata: dict[str, Any]
    created_at: datetime


class IndexedPagePage(BaseModel):
    items: list[IndexedPageRead]
    page: int
    page_size: int
    total: int
    pages: int


class IndexedChunkRead(BaseModel):
    id: uuid.UUID
    document_version_id: uuid.UUID
    indexing_run_id: uuid.UUID
    chunk_index: int
    content: str
    content_hash: str
    token_count: int
    character_count: int
    page_start: int
    page_end: int
    source_spans: list[dict[str, Any]]
    metadata: dict[str, Any]
    embedding_available: bool
    created_at: datetime


class IndexedChunkPage(BaseModel):
    items: list[IndexedChunkRead]
    page: int
    page_size: int
    total: int
    pages: int
