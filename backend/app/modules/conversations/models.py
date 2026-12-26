import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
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
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.rag.models import JSON_INDEXING
from db.base import Base


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "organization_id",
            "owner_profile_id",
            name="uq_conversations_owner_org",
        ),
        ForeignKeyConstraint(
            ["organization_id"],
            ["infera.organizations.id"],
            ondelete="CASCADE",
            name="fk_conversations_organization",
        ),
        ForeignKeyConstraint(
            ["owner_profile_id"],
            ["infera.profiles.id"],
            ondelete="CASCADE",
            name="fk_conversations_owner",
        ),
        Index(
            "ix_conversations_owner_recent",
            "organization_id",
            "owner_profile_id",
            "updated_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    owner_profile_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    title: Mapped[str] = mapped_column(
        String(160), nullable=False, default="New conversation"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    last_message_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    __table_args__ = (
        CheckConstraint("role IN ('USER', 'ASSISTANT')", name="valid_role"),
        CheckConstraint(
            "status IN ('PROCESSING', 'COMPLETED', 'FAILED')",
            name="valid_status",
        ),
        CheckConstraint(
            "answer_status IS NULL OR answer_status IN "
            "('ANSWERED', 'INSUFFICIENT_EVIDENCE', 'CLARIFICATION_NEEDED', "
            "'CONFLICTING_EVIDENCE')",
            name="valid_answer_status",
        ),
        UniqueConstraint(
            "id",
            "organization_id",
            "conversation_id",
            "owner_profile_id",
            name="uq_conversation_messages_id_org_conversation_owner",
        ),
        ForeignKeyConstraint(
            ["conversation_id", "organization_id", "owner_profile_id"],
            [
                "infera.conversations.id",
                "infera.conversations.organization_id",
                "infera.conversations.owner_profile_id",
            ],
            ondelete="CASCADE",
            name="fk_conversation_messages_conversation_owner",
        ),
        Index(
            "uq_conversation_user_request",
            "conversation_id",
            "request_id",
            unique=True,
            postgresql_where=text("role = 'USER' AND request_id IS NOT NULL"),
        ),
        Index(
            "ix_conversation_messages_history",
            "conversation_id",
            "created_at",
            "id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    owner_profile_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="COMPLETED"
    )
    answer_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    request_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class RagExecution(Base):
    __tablename__ = "rag_executions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PROCESSING', 'COMPLETED', 'FAILED')",
            name="valid_status",
        ),
        CheckConstraint(
            "outcome IS NULL OR outcome IN "
            "('ANSWERED', 'INSUFFICIENT_EVIDENCE', 'CLARIFICATION_NEEDED', "
            "'CONFLICTING_EVIDENCE')",
            name="valid_outcome",
        ),
        CheckConstraint("top_k >= 1 AND top_k <= 20", name="valid_top_k"),
        CheckConstraint(
            "query_resolution_duration_ms IS NULL OR query_resolution_duration_ms >= 0",
            name="nonnegative_query_resolution_duration",
        ),
        CheckConstraint(
            "retrieval_duration_ms IS NULL OR retrieval_duration_ms >= 0",
            name="nonnegative_retrieval_duration",
        ),
        CheckConstraint(
            "query_embedding_duration_ms IS NULL OR query_embedding_duration_ms >= 0",
            name="nonnegative_query_embedding_duration",
        ),
        CheckConstraint(
            "database_retrieval_duration_ms IS NULL OR database_retrieval_duration_ms >= 0",
            name="nonnegative_database_retrieval_duration",
        ),
        CheckConstraint(
            "context_duration_ms IS NULL OR context_duration_ms >= 0",
            name="nonnegative_context_duration",
        ),
        CheckConstraint(
            "generation_duration_ms IS NULL OR generation_duration_ms >= 0",
            name="nonnegative_generation_duration",
        ),
        CheckConstraint(
            "validation_duration_ms IS NULL OR validation_duration_ms >= 0",
            name="nonnegative_validation_duration",
        ),
        CheckConstraint(
            "total_duration_ms IS NULL OR total_duration_ms >= 0",
            name="nonnegative_total_duration",
        ),
        UniqueConstraint("id", "organization_id", name="uq_rag_executions_id_org"),
        UniqueConstraint(
            "conversation_id",
            "request_id",
            name="uq_rag_executions_conversation_request",
        ),
        UniqueConstraint(
            "id",
            "organization_id",
            "conversation_id",
            "assistant_message_id",
            name="uq_rag_executions_assistant_message_ref",
        ),
        ForeignKeyConstraint(
            ["conversation_id", "organization_id", "owner_profile_id"],
            [
                "infera.conversations.id",
                "infera.conversations.organization_id",
                "infera.conversations.owner_profile_id",
            ],
            ondelete="CASCADE",
            name="fk_rag_executions_conversation_owner",
        ),
        ForeignKeyConstraint(
            [
                "user_message_id",
                "organization_id",
                "conversation_id",
                "owner_profile_id",
            ],
            [
                "infera.conversation_messages.id",
                "infera.conversation_messages.organization_id",
                "infera.conversation_messages.conversation_id",
                "infera.conversation_messages.owner_profile_id",
            ],
            ondelete="CASCADE",
            name="fk_rag_executions_user_message",
        ),
        ForeignKeyConstraint(
            [
                "assistant_message_id",
                "organization_id",
                "conversation_id",
                "owner_profile_id",
            ],
            [
                "infera.conversation_messages.id",
                "infera.conversation_messages.organization_id",
                "infera.conversation_messages.conversation_id",
                "infera.conversation_messages.owner_profile_id",
            ],
            ondelete="CASCADE",
            name="fk_rag_executions_assistant_message",
        ),
        Index("ix_rag_executions_org_created", "organization_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    owner_profile_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    user_message_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    assistant_message_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="PROCESSING"
    )
    outcome: Mapped[str | None] = mapped_column(String(32), nullable=True)
    effective_query: Mapped[str | None] = mapped_column(Text, nullable=True)
    query_resolution: Mapped[dict[str, Any]] = mapped_column(
        JSON_INDEXING, nullable=False, server_default=text("'{}'")
    )
    retrieval_options: Mapped[dict[str, Any]] = mapped_column(
        JSON_INDEXING, nullable=False, server_default=text("'{}'")
    )
    configuration_id_snapshot: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, nullable=True
    )
    configuration_name_snapshot: Mapped[str | None] = mapped_column(
        String(120), nullable=True
    )
    retrieval_strategy: Mapped[str | None] = mapped_column(String(32), nullable=True)
    retrieved_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    top_k: Mapped[int] = mapped_column(Integer, nullable=False, server_default="5")
    context_chunk_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    context_token_estimate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    context_token_count_is_estimate: Mapped[bool] = mapped_column(
        nullable=False, server_default=text("true")
    )
    embedding_model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    embedding_model_revision: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    embedding_dimensions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokenizer_revision: Mapped[str | None] = mapped_column(String(255), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    prompt_template_version: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )
    generation_options: Mapped[dict[str, Any]] = mapped_column(
        JSON_INDEXING, nullable=False, server_default=text("'{}'")
    )
    finish_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    query_resolution_duration_ms: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    query_embedding_duration_ms: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    database_retrieval_duration_ms: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    retrieval_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    context_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    generation_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    validation_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class RagExecutionEvidence(Base):
    __tablename__ = "rag_execution_evidence"
    __table_args__ = (
        CheckConstraint("rank > 0", name="positive_rank"),
        CheckConstraint(
            "cosine_similarity >= -1 AND cosine_similarity <= 1",
            name="valid_cosine_similarity",
        ),
        UniqueConstraint(
            "execution_id",
            "source_id",
            name="uq_rag_execution_evidence_execution_source",
        ),
        UniqueConstraint(
            "id",
            "organization_id",
            "execution_id",
            name="uq_rag_execution_evidence_id_org_execution",
        ),
        ForeignKeyConstraint(
            ["execution_id", "organization_id"],
            ["infera.rag_executions.id", "infera.rag_executions.organization_id"],
            ondelete="CASCADE",
            name="fk_rag_evidence_execution_org",
        ),
        ForeignKeyConstraint(
            ["source_chunk_id", "source_organization_id"],
            ["infera.chunks.id", "infera.chunks.organization_id"],
            ondelete="SET NULL",
            name="fk_rag_evidence_chunk_org",
        ),
        Index("ix_rag_execution_evidence_chunk", "source_chunk_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    execution_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_id: Mapped[str] = mapped_column(String(32), nullable=False)
    source_chunk_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    source_organization_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, nullable=True
    )
    source_chunk_id_snapshot: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_document_id_snapshot: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_document_version_id_snapshot: Mapped[uuid.UUID] = mapped_column(
        Uuid, nullable=False
    )
    source_indexing_run_id_snapshot: Mapped[uuid.UUID] = mapped_column(
        Uuid, nullable=False
    )
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    cosine_similarity: Mapped[float] = mapped_column(nullable=False)
    source_page_numbers: Mapped[list[int]] = mapped_column(
        JSON_INDEXING, nullable=False
    )
    context_included: Mapped[bool] = mapped_column(
        nullable=False, server_default=text("false")
    )
    history_dependency: Mapped[bool] = mapped_column(
        nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MessageCitation(Base):
    __tablename__ = "message_citations"
    __table_args__ = (
        UniqueConstraint(
            "assistant_message_id",
            "source_id",
            name="uq_message_citations_assistant_source",
        ),
        ForeignKeyConstraint(
            [
                "assistant_message_id",
                "organization_id",
                "conversation_id",
                "owner_profile_id",
            ],
            [
                "infera.conversation_messages.id",
                "infera.conversation_messages.organization_id",
                "infera.conversation_messages.conversation_id",
                "infera.conversation_messages.owner_profile_id",
            ],
            ondelete="CASCADE",
            name="fk_message_citations_assistant_message",
        ),
        ForeignKeyConstraint(
            ["evidence_id", "organization_id", "execution_id"],
            [
                "infera.rag_execution_evidence.id",
                "infera.rag_execution_evidence.organization_id",
                "infera.rag_execution_evidence.execution_id",
            ],
            ondelete="CASCADE",
            name="fk_message_citations_evidence_execution",
        ),
        Index("ix_message_citations_conversation", "conversation_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    owner_profile_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    assistant_message_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    execution_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_id: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
