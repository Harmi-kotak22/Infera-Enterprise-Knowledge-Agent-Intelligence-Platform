import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base

JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "visibility IN ('ORGANIZATION', 'RESTRICTED')",
            name="valid_visibility",
        ),
        CheckConstraint(
            "lifecycle_status IN ('ACTIVE', 'ARCHIVED', 'DELETION_PENDING')",
            name="valid_lifecycle_status",
        ),
        UniqueConstraint("id", "organization_id", name="uq_documents_id_org"),
        ForeignKeyConstraint(
            ["organization_id"],
            ["infera.organizations.id"],
            name="fk_documents_organization_id",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["created_by"],
            ["infera.profiles.id"],
            name="fk_documents_created_by",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["archived_by"],
            ["infera.profiles.id"],
            name="fk_documents_archived_by",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["id", "current_version_id"],
            [
                "infera.document_versions.document_id",
                "infera.document_versions.id",
            ],
            name="fk_documents_current_version",
            ondelete="RESTRICT",
        ),
        Index("ix_documents_org_lifecycle_updated", "organization_id", "lifecycle_status", "updated_at"),
        Index("ix_documents_org_visibility", "organization_id", "visibility"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tags: Mapped[list[str]] = mapped_column(
        JSON_DOCUMENT, nullable=False, default=list, server_default=text("'[]'")
    )
    visibility: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="ORGANIZATION"
    )
    lifecycle_status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="ACTIVE"
    )
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    archived_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (
        CheckConstraint("version_number > 0", name="positive_version_number"),
        CheckConstraint("file_size_bytes > 0", name="positive_file_size"),
        CheckConstraint("page_count > 0", name="positive_page_count"),
        CheckConstraint(
            "processing_status IN ('PENDING', 'PROCESSING', 'READY', 'FAILED')",
            name="valid_processing_status",
        ),
        UniqueConstraint("document_id", "version_number", name="uq_doc_version_number"),
        UniqueConstraint("document_id", "id", name="uq_doc_version_document_id"),
        UniqueConstraint(
            "id", "organization_id", name="uq_doc_version_id_org"
        ),
        UniqueConstraint(
            "organization_id", "content_hash", name="uq_doc_version_org_hash"
        ),
        UniqueConstraint("storage_path", name="uq_doc_version_storage_path"),
        ForeignKeyConstraint(
            ["document_id", "organization_id"],
            ["infera.documents.id", "infera.documents.organization_id"],
            name="fk_doc_versions_document_org",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["uploaded_by"],
            ["infera.profiles.id"],
            name="fk_doc_versions_uploaded_by",
            ondelete="RESTRICT",
        ),
        Index("ix_doc_versions_org_hash", "organization_id", "content_hash"),
        Index("ix_doc_versions_document_created", "document_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False)
    change_notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    processing_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="PENDING"
    )
    processing_error: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    uploaded_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DocumentPermission(Base):
    __tablename__ = "document_permissions"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "membership_id", name="uq_doc_permission_member"
        ),
        ForeignKeyConstraint(
            ["document_id", "organization_id"],
            ["infera.documents.id", "infera.documents.organization_id"],
            name="fk_doc_permissions_document_org",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["membership_id", "organization_id"],
            ["infera.memberships.id", "infera.memberships.organization_id"],
            name="fk_doc_permissions_membership_org",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["granted_by"],
            ["infera.profiles.id"],
            name="fk_doc_permissions_granted_by",
            ondelete="RESTRICT",
        ),
        Index("ix_doc_permissions_membership", "membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    granted_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DocumentActivity(Base):
    __tablename__ = "document_activities"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id"],
            ["infera.organizations.id"],
            name="fk_doc_activities_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["document_id"],
            ["infera.documents.id"],
            name="fk_doc_activities_document",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["document_version_id"],
            ["infera.document_versions.id"],
            name="fk_doc_activities_version",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["actor_profile_id"],
            ["infera.profiles.id"],
            name="fk_doc_activities_actor",
            ondelete="SET NULL",
        ),
        Index("ix_doc_activities_org_created", "organization_id", "created_at"),
        Index("ix_doc_activities_document_created", "document_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    document_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    actor_profile_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSON_DOCUMENT, nullable=False, default=dict, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

