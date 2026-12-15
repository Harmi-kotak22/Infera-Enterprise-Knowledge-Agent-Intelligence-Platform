import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DocumentVisibility = Literal["ORGANIZATION", "RESTRICTED"]
DocumentLifecycleStatus = Literal["ACTIVE", "ARCHIVED", "DELETION_PENDING"]
ProcessingStatus = Literal["PENDING", "PROCESSING", "READY", "FAILED"]


class DocumentMetadataFields(BaseModel):
    title: Annotated[str | None, Field(default=None, max_length=255)] = None
    description: Annotated[str | None, Field(default=None, max_length=2000)] = None
    category: Annotated[str | None, Field(default=None, max_length=100)] = None
    tags: list[Annotated[str, Field(min_length=1, max_length=50)]] = Field(
        default_factory=list, max_length=10
    )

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


class DocumentUploadMetadata(DocumentMetadataFields):
    visibility: DocumentVisibility = "ORGANIZATION"
    authorized_membership_ids: list[uuid.UUID] = Field(default_factory=list)

    @field_validator("authorized_membership_ids")
    @classmethod
    def unique_memberships(cls, values: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(values) != len(set(values)):
            raise ValueError("Membership IDs must be unique")
        return values


class DocumentMetadataUpdate(DocumentMetadataFields):
    model_config = ConfigDict(extra="forbid")

    @field_validator("title")
    @classmethod
    def title_cannot_be_null(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("Title cannot be null")
        return value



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
    change_notes: str | None = None
    is_current: bool = True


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


class DocumentVersionRead(DocumentVersionSummary):
    document_id: uuid.UUID
    uploaded_at: datetime


class DocumentVersionPage(BaseModel):
    items: list[DocumentVersionRead]
    page: int
    page_size: int
    total: int
    pages: int


class DocumentPermissionMember(BaseModel):
    membership_id: uuid.UUID
    profile_id: uuid.UUID
    display_name: str
    is_active: bool
    granted_at: datetime


class DocumentPermissionsRead(BaseModel):
    document_id: uuid.UUID
    visibility: DocumentVisibility
    authorized_members: list[DocumentPermissionMember]


class DocumentPermissionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    visibility: DocumentVisibility
    authorized_membership_ids: list[uuid.UUID] = Field(default_factory=list)

    @field_validator("authorized_membership_ids")
    @classmethod
    def unique_memberships(cls, values: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(values) != len(set(values)):
            raise ValueError("Membership IDs must be unique")
        return values


class DocumentLifecycleRead(BaseModel):
    document_id: uuid.UUID
    lifecycle_status: DocumentLifecycleStatus
    updated_at: datetime


class DocumentDeletionConfirmation(BaseModel):
    confirmation: str = Field(min_length=1, max_length=255)


class DocumentDeletionPendingRead(BaseModel):
    id: uuid.UUID
    title: str
    lifecycle_status: Literal["DELETION_PENDING"]
    updated_at: datetime


class DocumentDeletionPendingPage(BaseModel):
    items: list[DocumentDeletionPendingRead]
    page: int
    page_size: int
    total: int
    pages: int


class DocumentActivityRead(BaseModel):
    action: Literal[
        "DOCUMENT_UPLOADED",
        "METADATA_UPDATED",
        "VERSION_UPLOADED",
        "PERMISSIONS_UPDATED",
        "DOCUMENT_ARCHIVED",
        "DOCUMENT_RESTORED",
        "DOCUMENT_DELETION_REQUESTED",
        "DOCUMENT_DELETED",
    ]
    actor_profile_id: uuid.UUID | None
    actor_name: str | None
    document_id: uuid.UUID | None
    document_version_id: uuid.UUID | None
    created_at: datetime
    details: dict[str, str | int | None]


class DocumentActivityPage(BaseModel):
    items: list[DocumentActivityRead]
    page: int
    page_size: int
    total: int
    pages: int

