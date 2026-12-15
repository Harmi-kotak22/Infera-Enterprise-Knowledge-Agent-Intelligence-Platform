import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base

JSON_INDEXING = JSON().with_variant(JSONB(), "postgresql")
SUPPORTED_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
SUPPORTED_EMBEDDING_DIMENSIONS = 384
DEFAULT_CHUNK_SIZE = 200
DEFAULT_CHUNK_OVERLAP = 40
PREPROCESSING_VERSION = "infera-clean-v1"


class IndexingConfiguration(Base):
    __tablename__ = "indexing_configurations"
    __table_args__ = (
        CheckConstraint(
            "chunking_strategy IN ('FIXED_SIZE', 'RECURSIVE')",
            name="valid_chunking_strategy",
        ),
        CheckConstraint("chunk_size > 0", name="positive_chunk_size"),
        CheckConstraint(
            "chunk_overlap >= 0 AND chunk_overlap < chunk_size",
            name="valid_chunk_overlap",
        ),
        CheckConstraint(
            "embedding_model = 'sentence-transformers/all-MiniLM-L6-v2'",
            name="supported_embedding_model",
        ),
        CheckConstraint(
            "embedding_dimensions = 384",
            name="supported_embedding_dimensions",
        ),
        UniqueConstraint("id", "organization_id", name="uq_indexing_config_id_org"),
        ForeignKeyConstraint(
            ["organization_id"],
            ["infera.organizations.id"],
            name="fk_indexing_config_organization",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["created_by"],
            ["infera.profiles.id"],
            name="fk_indexing_config_created_by",
            ondelete="RESTRICT",
        ),
        Index(
            "uq_indexing_config_default_org",
            "organization_id",
            unique=True,
            postgresql_where=text("is_default IS TRUE"),
        ),
        Index("ix_indexing_config_org_created", "organization_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    chunking_strategy: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="FIXED_SIZE"
    )
    chunk_size: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=str(DEFAULT_CHUNK_SIZE)
    )
    chunk_overlap: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=str(DEFAULT_CHUNK_OVERLAP)
    )
    embedding_model: Mapped[str] = mapped_column(
        String(255), nullable=False, server_default=SUPPORTED_EMBEDDING_MODEL
    )
    embedding_dimensions: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=str(SUPPORTED_EMBEDDING_DIMENSIONS)
    )
    preprocessing_version: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default=PREPROCESSING_VERSION
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class IndexingRun(Base):
    __tablename__ = "indexing_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'READY', 'FAILED', 'CANCELLED')",
            name="valid_status",
        ),
        CheckConstraint("total_pages >= 0", name="nonnegative_total_pages"),
        CheckConstraint("extracted_pages >= 0", name="nonnegative_extracted_pages"),
        CheckConstraint(
            "extracted_pages <= total_pages",
            name="extracted_pages_within_total",
        ),
        CheckConstraint("total_chunks >= 0", name="nonnegative_total_chunks"),
        CheckConstraint("total_tokens >= 0", name="nonnegative_total_tokens"),
        CheckConstraint("total_embeddings >= 0", name="nonnegative_total_embeddings"),
        CheckConstraint(
            "download_duration_ms IS NULL OR download_duration_ms >= 0",
            name="nonnegative_download_duration",
        ),
        CheckConstraint(
            "extraction_duration_ms IS NULL OR extraction_duration_ms >= 0",
            name="nonnegative_extraction_duration",
        ),
        CheckConstraint(
            "preprocessing_duration_ms IS NULL OR preprocessing_duration_ms >= 0",
            name="nonnegative_preprocessing_duration",
        ),
        CheckConstraint(
            "chunking_duration_ms IS NULL OR chunking_duration_ms >= 0",
            name="nonnegative_chunking_duration",
        ),
        CheckConstraint(
            "embedding_duration_ms IS NULL OR embedding_duration_ms >= 0",
            name="nonnegative_embedding_duration",
        ),
        CheckConstraint(
            "total_duration_ms IS NULL OR total_duration_ms >= 0",
            name="nonnegative_total_duration",
        ),
        UniqueConstraint("id", "organization_id", name="uq_indexing_run_id_org"),
        UniqueConstraint(
            "id",
            "document_version_id",
            "organization_id",
            name="uq_indexing_run_version_org",
        ),
        ForeignKeyConstraint(
            ["document_version_id", "organization_id"],
            ["infera.document_versions.id", "infera.document_versions.organization_id"],
            name="fk_indexing_run_version_org",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["configuration_id", "organization_id"],
            [
                "infera.indexing_configurations.id",
                "infera.indexing_configurations.organization_id",
            ],
            name="fk_indexing_run_config_org",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["requested_by"],
            ["infera.profiles.id"],
            name="fk_indexing_run_requested_by",
            ondelete="RESTRICT",
        ),
        Index("ix_indexing_runs_org_created", "organization_id", "created_at"),
        Index(
            "ix_indexing_runs_version_created",
            "document_version_id",
            "created_at",
        ),
        Index("ix_indexing_runs_org_status", "organization_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    document_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    configuration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    configuration_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSON_INDEXING, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="PENDING"
    )
    current_stage: Mapped[str | None] = mapped_column(String(50), nullable=True)
    total_pages: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    extracted_pages: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    total_chunks: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    total_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    total_embeddings: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    download_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model_revision: Mapped[str | None] = mapped_column(String(255), nullable=True)
    tokenizer_revision: Mapped[str | None] = mapped_column(String(255), nullable=True)
    extraction_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    preprocessing_duration_ms: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    chunking_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    embedding_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class DocumentPage(Base):
    __tablename__ = "document_pages"
    __table_args__ = (
        CheckConstraint("page_number > 0", name="positive_page_number"),
        CheckConstraint("character_count >= 0", name="nonnegative_character_count"),
        CheckConstraint("token_count >= 0", name="nonnegative_token_count"),
        CheckConstraint(
            "extraction_status IN ('EXTRACTED', 'EMPTY', 'IMAGE_ONLY', 'FAILED')",
            name="valid_extraction_status",
        ),
        UniqueConstraint(
            "indexing_run_id", "page_number", name="uq_document_page_run_number"
        ),
        ForeignKeyConstraint(
            ["indexing_run_id", "document_version_id", "organization_id"],
            [
                "infera.indexing_runs.id",
                "infera.indexing_runs.document_version_id",
                "infera.indexing_runs.organization_id",
            ],
            name="fk_document_page_run_version_org",
            ondelete="CASCADE",
        ),
        Index(
            "ix_document_pages_version_run",
            "document_version_id",
            "indexing_run_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    document_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    indexing_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    cleaned_text: Mapped[str] = mapped_column(Text, nullable=False)
    character_count: Mapped[int] = mapped_column(Integer, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    extraction_status: Mapped[str] = mapped_column(String(20), nullable=False)
    extraction_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSON_INDEXING, nullable=False, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        CheckConstraint("chunk_index >= 0", name="nonnegative_chunk_index"),
        CheckConstraint("token_count > 0", name="positive_token_count"),
        CheckConstraint("character_count > 0", name="positive_character_count"),
        CheckConstraint("page_start > 0", name="positive_page_start"),
        CheckConstraint("page_end >= page_start", name="valid_page_range"),
        UniqueConstraint("indexing_run_id", "chunk_index", name="uq_chunk_run_index"),
        UniqueConstraint("id", "organization_id", name="uq_chunk_id_org"),
        ForeignKeyConstraint(
            ["indexing_run_id", "document_version_id", "organization_id"],
            [
                "infera.indexing_runs.id",
                "infera.indexing_runs.document_version_id",
                "infera.indexing_runs.organization_id",
            ],
            name="fk_chunk_run_version_org",
            ondelete="CASCADE",
        ),
        Index("ix_chunks_version_run", "document_version_id", "indexing_run_id"),
        Index("ix_chunks_org_hash", "organization_id", "content_hash"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    document_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    indexing_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    character_count: Mapped[int] = mapped_column(Integer, nullable=False)
    page_start: Mapped[int] = mapped_column(Integer, nullable=False)
    page_end: Mapped[int] = mapped_column(Integer, nullable=False)
    source_spans: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON_INDEXING, nullable=False
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSON_INDEXING, nullable=False, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ChunkEmbedding(Base):
    __tablename__ = "chunk_embeddings"
    __table_args__ = (
        CheckConstraint(
            "embedding_model = 'sentence-transformers/all-MiniLM-L6-v2'",
            name="supported_embedding_model",
        ),
        CheckConstraint(
            "embedding_dimensions = 384",
            name="supported_embedding_dimensions",
        ),
        UniqueConstraint("chunk_id", name="uq_chunk_embedding_chunk"),
        ForeignKeyConstraint(
            ["chunk_id", "organization_id"],
            ["infera.chunks.id", "infera.chunks.organization_id"],
            name="fk_chunk_embedding_chunk_org",
            ondelete="CASCADE",
        ),
        Index("ix_chunk_embeddings_org", "organization_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    chunk_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    embedding_model: Mapped[str] = mapped_column(
        String(255), nullable=False, server_default=SUPPORTED_EMBEDDING_MODEL
    )
    embedding_dimensions: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=str(SUPPORTED_EMBEDDING_DIMENSIONS)
    )
    embedding: Mapped[list[float]] = mapped_column(Vector(384), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class IndexingJob(Base):
    __tablename__ = "indexing_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="valid_status",
        ),
        CheckConstraint("attempt_count >= 0", name="nonnegative_attempt_count"),
        CheckConstraint("max_attempts > 0", name="positive_max_attempts"),
        CheckConstraint(
            "attempt_count <= max_attempts",
            name="attempts_within_limit",
        ),
        UniqueConstraint("indexing_run_id", name="uq_indexing_job_run"),
        ForeignKeyConstraint(
            ["indexing_run_id", "organization_id"],
            ["infera.indexing_runs.id", "infera.indexing_runs.organization_id"],
            name="fk_indexing_job_run_org",
            ondelete="CASCADE",
        ),
        Index("ix_indexing_jobs_status_available", "status", "available_at"),
        Index("ix_indexing_jobs_org_created", "organization_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    indexing_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="QUEUED"
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="3"
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    locked_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
