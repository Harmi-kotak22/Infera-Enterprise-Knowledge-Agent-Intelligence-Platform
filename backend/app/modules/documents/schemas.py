import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

DocumentVisibility = Literal["ORGANIZATION", "RESTRICTED"]
DocumentLifecycleStatus = Literal["ACTIVE", "ARCHIVED", "DELETION_PENDING"]
ProcessingStatus = Literal["PENDING", "PROCESSING", "READY", "FAILED"]


class DocumentUploadMetadata(BaseModel):
    title: Annotated[str | None, Field(default=None, max_length=255)] = None
    description: Annotated[str | None, Field(default=None, max_length=2000)] = None
    category: Annotated[str | None, Field(default=None, max_length=100)] = None
    tags: list[Annotated[str, Field(min_length=1, max_length=50)]] = Field(
        default_factory=list, max_length=10
    )
    visibility: DocumentVisibility = "ORGANIZATION"
    authorized_membership_ids: list[uuid.UUID] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Title cannot be blank")
        return value

    @field_validator("description", "category")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("tags")
    @classmethod
    def normalize_unique_tags(cls, values: list[str]) -> list[str]:
        unique: dict[str, str] = {}
        for value in values:
            tag = value.strip()
            if not tag:
                raise ValueError("Tags cannot be blank")
            unique.setdefault(tag.casefold(), tag)
        if len(unique) > 10:
            raise ValueError("A maximum of 10 unique tags is allowed")
        return list(unique.values())

    @field_validator("authorized_membership_ids")
    @classmethod
    def unique_memberships(cls, values: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(values) != len(set(values)):
            raise ValueError("Membership IDs must be unique")
        return values


class DocumentVersionSummary(BaseModel):
    id: uuid.UUID
    version_number: int
    original_filename: str
    file_size_bytes: int
    page_count: int
    processing_status: ProcessingStatus
    uploaded_by: uuid.UUID
    uploader_name: str
    created_at: datetime


class DocumentRead(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    category: str | None
    tags: list[str]
    visibility: DocumentVisibility
    lifecycle_status: DocumentLifecycleStatus
    created_by: uuid.UUID
    creator_name: str
    created_at: datetime
    updated_at: datetime
    current_version: DocumentVersionSummary | None


class DocumentPage(BaseModel):
    items: list[DocumentRead]
    page: int
    page_size: int
    total: int
    pages: int


class DocumentSummary(BaseModel):
    active_document_count: int
    archived_document_count: int
    processing_status_counts: dict[ProcessingStatus, int]
    restricted_document_count: int
    total_retained_storage_bytes: int


class DocumentUploadSuccess(BaseModel):
    success: Literal[True] = True
    document: DocumentRead


class DocumentUploadFailure(BaseModel):
    success: Literal[False] = False
    filename: str
    status_code: int
    message: str
    existing_document_id: uuid.UUID | None = None
    existing_version_id: uuid.UUID | None = None


class BatchDocumentUploadResult(BaseModel):
    results: list[DocumentUploadSuccess | DocumentUploadFailure]
    succeeded: int
    failed: int

