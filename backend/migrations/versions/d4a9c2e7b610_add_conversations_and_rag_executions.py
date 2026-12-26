"""add conversations and rag executions

Revision ID: d4a9c2e7b610
Revises: 8c41d6a2f930
Create Date: 2026-12-16 12:48:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d4a9c2e7b610"
down_revision: str | Sequence[str] | None = "8c41d6a2f930"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = sa.Uuid()
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", UUID, nullable=False),
        sa.Column("organization_id", UUID, nullable=False),
        sa.Column("owner_profile_id", UUID, nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["infera.organizations.id"],
            name="fk_conversations_organization",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_profile_id"],
            ["infera.profiles.id"],
            name="fk_conversations_owner",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_conversations"),
        sa.UniqueConstraint(
            "id",
            "organization_id",
            "owner_profile_id",
            name="uq_conversations_owner_org",
        ),
        schema="infera",
    )
    op.create_index(
        "ix_conversations_owner_recent",
        "conversations",
        ["organization_id", "owner_profile_id", "updated_at"],
        schema="infera",
    )

    op.create_table(
        "conversation_messages",
        sa.Column("id", UUID, nullable=False),
        sa.Column("organization_id", UUID, nullable=False),
        sa.Column("conversation_id", UUID, nullable=False),
        sa.Column("owner_profile_id", UUID, nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default="COMPLETED", nullable=False
        ),
        sa.Column("answer_status", sa.String(length=32), nullable=True),
        sa.Column("request_id", UUID, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "role IN ('USER', 'ASSISTANT')", name="ck_conversation_messages_valid_role"
        ),
        sa.CheckConstraint(
            "status IN ('PROCESSING', 'COMPLETED', 'FAILED')",
            name="ck_conversation_messages_valid_status",
        ),
        sa.CheckConstraint(
            "answer_status IS NULL OR answer_status IN "
            "('ANSWERED', 'INSUFFICIENT_EVIDENCE', 'CLARIFICATION_NEEDED', "
            "'CONFLICTING_EVIDENCE')",
            name="ck_conversation_messages_valid_answer_status",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id", "organization_id", "owner_profile_id"],
            [
                "infera.conversations.id",
                "infera.conversations.organization_id",
                "infera.conversations.owner_profile_id",
            ],
            name="fk_conversation_messages_conversation_owner",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_conversation_messages"),
        sa.UniqueConstraint(
            "id",
            "organization_id",
            "conversation_id",
            "owner_profile_id",
            name="uq_conversation_messages_id_org_conversation_owner",
        ),
        schema="infera",
    )
    op.create_index(
        "uq_conversation_user_request",
        "conversation_messages",
        ["conversation_id", "request_id"],
        unique=True,
        schema="infera",
        postgresql_where=sa.text("role = 'USER' AND request_id IS NOT NULL"),
    )
    op.create_index(
        "ix_conversation_messages_history",
        "conversation_messages",
        ["conversation_id", "created_at", "id"],
        schema="infera",
    )

    op.create_table(
        "rag_executions",
        sa.Column("id", UUID, nullable=False),
        sa.Column("organization_id", UUID, nullable=False),
        sa.Column("conversation_id", UUID, nullable=False),
        sa.Column("owner_profile_id", UUID, nullable=False),
        sa.Column("user_message_id", UUID, nullable=False),
        sa.Column("assistant_message_id", UUID, nullable=True),
        sa.Column("request_id", UUID, nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default="PROCESSING", nullable=False
        ),
        sa.Column("outcome", sa.String(length=32), nullable=True),
        sa.Column("effective_query", sa.Text(), nullable=True),
        sa.Column(
            "query_resolution", JSON, server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column(
            "retrieval_options", JSON, server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("configuration_id_snapshot", UUID, nullable=True),
        sa.Column("configuration_name_snapshot", sa.String(length=120), nullable=True),
        sa.Column("retrieval_strategy", sa.String(length=32), nullable=True),
        sa.Column("retrieved_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "context_chunk_count", sa.Integer(), server_default="0", nullable=False
        ),
        sa.Column("context_token_estimate", sa.Integer(), nullable=True),
        sa.Column(
            "context_token_count_is_estimate",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("embedding_model", sa.String(length=255), nullable=True),
        sa.Column("embedding_model_revision", sa.String(length=255), nullable=True),
        sa.Column("embedding_dimensions", sa.Integer(), nullable=True),
        sa.Column("tokenizer_revision", sa.String(length=255), nullable=True),
        sa.Column("provider", sa.String(length=50), nullable=True),
        sa.Column("model_name", sa.String(length=255), nullable=True),
        sa.Column("prompt_template_version", sa.String(length=100), nullable=True),
        sa.Column(
            "generation_options", JSON, server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("finish_reason", sa.String(length=100), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("top_k", sa.Integer(), nullable=False),
        sa.Column("query_resolution_duration_ms", sa.Integer(), nullable=True),
        sa.Column("query_embedding_duration_ms", sa.Integer(), nullable=True),
        sa.Column("database_retrieval_duration_ms", sa.Integer(), nullable=True),
        sa.Column("retrieval_duration_ms", sa.Integer(), nullable=True),
        sa.Column("context_duration_ms", sa.Integer(), nullable=True),
        sa.Column("generation_duration_ms", sa.Integer(), nullable=True),
        sa.Column("validation_duration_ms", sa.Integer(), nullable=True),
        sa.Column("total_duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('PROCESSING', 'COMPLETED', 'FAILED')",
            name="ck_rag_executions_valid_status",
        ),
        sa.CheckConstraint(
            "outcome IS NULL OR outcome IN "
            "('ANSWERED', 'INSUFFICIENT_EVIDENCE', 'CLARIFICATION_NEEDED', "
            "'CONFLICTING_EVIDENCE')",
            name="ck_rag_executions_valid_outcome",
        ),
        sa.CheckConstraint(
            "top_k >= 1 AND top_k <= 20", name="ck_rag_executions_valid_top_k"
        ),
        sa.CheckConstraint(
            "query_resolution_duration_ms IS NULL OR query_resolution_duration_ms >= 0",
            name="ck_rag_executions_nonnegative_query_resolution_duration",
        ),
        sa.CheckConstraint(
            "retrieval_duration_ms IS NULL OR retrieval_duration_ms >= 0",
            name="ck_rag_executions_nonnegative_retrieval_duration",
        ),
        sa.CheckConstraint(
            "query_embedding_duration_ms IS NULL OR query_embedding_duration_ms >= 0",
            name="ck_rag_executions_nonnegative_query_embedding_duration",
        ),
        sa.CheckConstraint(
            "database_retrieval_duration_ms IS NULL OR database_retrieval_duration_ms >= 0",
            name="ck_rag_executions_nonnegative_database_retrieval_duration",
        ),
        sa.CheckConstraint(
            "context_duration_ms IS NULL OR context_duration_ms >= 0",
            name="ck_rag_executions_nonnegative_context_duration",
        ),
        sa.CheckConstraint(
            "generation_duration_ms IS NULL OR generation_duration_ms >= 0",
            name="ck_rag_executions_nonnegative_generation_duration",
        ),
        sa.CheckConstraint(
            "validation_duration_ms IS NULL OR validation_duration_ms >= 0",
            name="ck_rag_executions_nonnegative_validation_duration",
        ),
        sa.CheckConstraint(
            "total_duration_ms IS NULL OR total_duration_ms >= 0",
            name="ck_rag_executions_nonnegative_total_duration",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id", "organization_id", "owner_profile_id"],
            [
                "infera.conversations.id",
                "infera.conversations.organization_id",
                "infera.conversations.owner_profile_id",
            ],
            name="fk_rag_executions_conversation_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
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
            name="fk_rag_executions_user_message",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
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
            name="fk_rag_executions_assistant_message",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rag_executions"),
        sa.UniqueConstraint("id", "organization_id", name="uq_rag_executions_id_org"),
        sa.UniqueConstraint(
            "conversation_id",
            "request_id",
            name="uq_rag_executions_conversation_request",
        ),
        sa.UniqueConstraint(
            "id",
            "organization_id",
            "conversation_id",
            "assistant_message_id",
            name="uq_rag_executions_assistant_message_ref",
        ),
        schema="infera",
    )
    op.create_index(
        "ix_rag_executions_org_created",
        "rag_executions",
        ["organization_id", "created_at"],
        schema="infera",
    )

    op.create_table(
        "rag_execution_evidence",
        sa.Column("id", UUID, nullable=False),
        sa.Column("organization_id", UUID, nullable=False),
        sa.Column("execution_id", UUID, nullable=False),
        sa.Column("source_id", sa.String(length=32), nullable=False),
        sa.Column("source_chunk_id", UUID, nullable=True),
        sa.Column("source_organization_id", UUID, nullable=True),
        sa.Column("source_chunk_id_snapshot", UUID, nullable=False),
        sa.Column("source_document_id_snapshot", UUID, nullable=False),
        sa.Column("source_document_version_id_snapshot", UUID, nullable=False),
        sa.Column("source_indexing_run_id_snapshot", UUID, nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("cosine_similarity", sa.Float(), nullable=False),
        sa.Column("source_page_numbers", JSON, nullable=False),
        sa.Column(
            "context_included",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "history_dependency",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("rank > 0", name="ck_rag_execution_evidence_positive_rank"),
        sa.CheckConstraint(
            "cosine_similarity >= -1 AND cosine_similarity <= 1",
            name="ck_rag_execution_evidence_valid_cosine_similarity",
        ),
        sa.ForeignKeyConstraint(
            ["execution_id", "organization_id"],
            ["infera.rag_executions.id", "infera.rag_executions.organization_id"],
            name="fk_rag_evidence_execution_org",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_chunk_id", "source_organization_id"],
            ["infera.chunks.id", "infera.chunks.organization_id"],
            name="fk_rag_evidence_chunk_org",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rag_execution_evidence"),
        sa.UniqueConstraint(
            "execution_id",
            "source_id",
            name="uq_rag_execution_evidence_execution_source",
        ),
        sa.UniqueConstraint(
            "id",
            "organization_id",
            "execution_id",
            name="uq_rag_execution_evidence_id_org_execution",
        ),
        schema="infera",
    )
    op.create_index(
        "ix_rag_execution_evidence_chunk",
        "rag_execution_evidence",
        ["source_chunk_id"],
        schema="infera",
    )

    op.create_table(
        "message_citations",
        sa.Column("id", UUID, nullable=False),
        sa.Column("organization_id", UUID, nullable=False),
        sa.Column("conversation_id", UUID, nullable=False),
        sa.Column("owner_profile_id", UUID, nullable=False),
        sa.Column("assistant_message_id", UUID, nullable=False),
        sa.Column("execution_id", UUID, nullable=False),
        sa.Column("evidence_id", UUID, nullable=False),
        sa.Column("source_id", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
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
            name="fk_message_citations_assistant_message",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id", "organization_id", "execution_id"],
            [
                "infera.rag_execution_evidence.id",
                "infera.rag_execution_evidence.organization_id",
                "infera.rag_execution_evidence.execution_id",
            ],
            name="fk_message_citations_evidence_execution",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_message_citations"),
        sa.UniqueConstraint(
            "assistant_message_id",
            "source_id",
            name="uq_message_citations_assistant_source",
        ),
        schema="infera",
    )
    op.create_index(
        "ix_message_citations_conversation",
        "message_citations",
        ["conversation_id"],
        schema="infera",
    )

    op.execute(
        """
        CREATE FUNCTION infera.redact_conversation_answers(
            target_organization_id uuid,
            target_document_id uuid DEFAULT NULL,
            target_owner_profile_id uuid DEFAULT NULL
        ) RETURNS void
        LANGUAGE plpgsql
        AS $redact$
        DECLARE
            affected_message_ids uuid[];
        BEGIN
            SELECT array_agg(DISTINCT execution.assistant_message_id)
              INTO affected_message_ids
              FROM infera.rag_executions AS execution
              JOIN infera.rag_execution_evidence AS evidence
                ON evidence.execution_id = execution.id
               AND evidence.organization_id = execution.organization_id
             WHERE execution.organization_id = target_organization_id
               AND execution.assistant_message_id IS NOT NULL
               AND evidence.context_included IS TRUE
               AND (
                    target_document_id IS NULL
                    OR evidence.source_document_id_snapshot = target_document_id
               )
               AND (
                    target_owner_profile_id IS NULL
                    OR execution.owner_profile_id = target_owner_profile_id
               );

            IF affected_message_ids IS NOT NULL THEN
                UPDATE infera.conversation_messages
                   SET content = '', answer_status = NULL
                 WHERE organization_id = target_organization_id
                   AND id = ANY(affected_message_ids);

                UPDATE infera.rag_executions
                   SET effective_query = NULL
                 WHERE organization_id = target_organization_id
                   AND id IN (
                        SELECT evidence.execution_id
                          FROM infera.rag_execution_evidence AS evidence
                         WHERE evidence.organization_id = target_organization_id
                           AND evidence.context_included IS TRUE
                           AND (
                                target_document_id IS NULL
                                OR evidence.source_document_id_snapshot = target_document_id
                           )
                   )
                   AND (
                        target_owner_profile_id IS NULL
                        OR owner_profile_id = target_owner_profile_id
                   );

                DELETE FROM infera.message_citations
                 WHERE organization_id = target_organization_id
                   AND assistant_message_id = ANY(affected_message_ids);
            END IF;
        END;
        $redact$
        """
    )
    op.execute(
        """
        CREATE FUNCTION infera.redact_archived_document_answers()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $redact_document$
        BEGIN
            IF OLD.lifecycle_status = 'ACTIVE'
               AND NEW.lifecycle_status <> 'ACTIVE' THEN
                PERFORM infera.redact_conversation_answers(
                    NEW.organization_id,
                    NEW.id,
                    NULL
                );
            END IF;
            RETURN NEW;
        END;
        $redact_document$
        """
    )
    op.execute(
        """
        CREATE FUNCTION infera.redact_deleted_evidence_answers()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $redact_evidence$
        DECLARE
            evidence_owner uuid;
        BEGIN
            IF OLD.source_chunk_id IS NOT NULL AND NEW.source_chunk_id IS NULL THEN
                SELECT execution.owner_profile_id
                  INTO evidence_owner
                  FROM infera.rag_executions AS execution
                 WHERE execution.id = NEW.execution_id
                   AND execution.organization_id = NEW.organization_id;
                PERFORM infera.redact_conversation_answers(
                    NEW.organization_id,
                    NEW.source_document_id_snapshot,
                    evidence_owner
                );
            END IF;
            RETURN NEW;
        END;
        $redact_evidence$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_rag_evidence_redact_answers
        AFTER UPDATE OF source_chunk_id ON infera.rag_execution_evidence
        FOR EACH ROW
        EXECUTE FUNCTION infera.redact_deleted_evidence_answers()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_documents_redact_conversation_answers
        AFTER UPDATE OF lifecycle_status ON infera.documents
        FOR EACH ROW
        EXECUTE FUNCTION infera.redact_archived_document_answers()
        """
    )
    op.execute(
        """
        CREATE FUNCTION infera.redact_revoked_document_answers()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $redact_permission$
        DECLARE
            permission_owner uuid;
            permission_role text;
            document_visibility text;
        BEGIN
            SELECT membership.profile_id, membership.role
              INTO permission_owner, permission_role
              FROM infera.memberships AS membership
             WHERE membership.id = OLD.membership_id
               AND membership.organization_id = OLD.organization_id
               AND membership.is_active IS TRUE;

            SELECT document.visibility
              INTO document_visibility
              FROM infera.documents AS document
             WHERE document.id = OLD.document_id
               AND document.organization_id = OLD.organization_id;

            IF permission_owner IS NOT NULL
               AND permission_role <> 'ADMIN'
               AND document_visibility = 'RESTRICTED' THEN
                PERFORM infera.redact_conversation_answers(
                    OLD.organization_id,
                    OLD.document_id,
                    permission_owner
                );
            END IF;
            RETURN OLD;
        END;
        $redact_permission$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_document_permissions_redact_answers
        AFTER DELETE ON infera.document_permissions
        FOR EACH ROW
        EXECUTE FUNCTION infera.redact_revoked_document_answers()
        """
    )
    op.execute(
        """
        CREATE FUNCTION infera.redact_membership_answers()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $redact_membership$
        BEGIN
            IF TG_OP = 'DELETE'
               OR (OLD.is_active IS TRUE AND NEW.is_active IS FALSE)
               OR (OLD.role = 'ADMIN' AND NEW.role <> 'ADMIN') THEN
                PERFORM infera.redact_conversation_answers(
                    OLD.organization_id,
                    NULL,
                    OLD.profile_id
                );
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $redact_membership$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_memberships_redact_answers
        AFTER UPDATE OR DELETE ON infera.memberships
        FOR EACH ROW
        EXECUTE FUNCTION infera.redact_membership_answers()
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_memberships_redact_answers ON infera.memberships"
    )
    op.execute("DROP FUNCTION IF EXISTS infera.redact_membership_answers()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_document_permissions_redact_answers "
        "ON infera.document_permissions"
    )
    op.execute("DROP FUNCTION IF EXISTS infera.redact_revoked_document_answers()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_rag_evidence_redact_answers "
        "ON infera.rag_execution_evidence"
    )
    op.execute("DROP FUNCTION IF EXISTS infera.redact_deleted_evidence_answers()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_documents_redact_conversation_answers "
        "ON infera.documents"
    )
    op.execute("DROP FUNCTION IF EXISTS infera.redact_archived_document_answers()")
    op.execute(
        "DROP FUNCTION IF EXISTS infera.redact_conversation_answers(uuid, uuid, uuid)"
    )
    op.drop_index(
        "ix_message_citations_conversation",
        table_name="message_citations",
        schema="infera",
    )
    op.drop_table("message_citations", schema="infera")
    op.drop_index(
        "ix_rag_execution_evidence_chunk",
        table_name="rag_execution_evidence",
        schema="infera",
    )
    op.drop_table("rag_execution_evidence", schema="infera")
    op.drop_index(
        "ix_rag_executions_org_created", table_name="rag_executions", schema="infera"
    )
    op.drop_table("rag_executions", schema="infera")
    op.drop_index(
        "ix_conversation_messages_history",
        table_name="conversation_messages",
        schema="infera",
    )
    op.drop_index(
        "uq_conversation_user_request",
        table_name="conversation_messages",
        schema="infera",
    )
    op.drop_table("conversation_messages", schema="infera")
    op.drop_index(
        "ix_conversations_owner_recent", table_name="conversations", schema="infera"
    )
    op.drop_table("conversations", schema="infera")
