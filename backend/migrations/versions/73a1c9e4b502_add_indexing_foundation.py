"""add indexing foundation

Revision ID: 73a1c9e4b502
Revises: 4f7c2d9a1e63
Create Date: 2026-12-12 17:57:16

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "73a1c9e4b502"
down_revision: str | Sequence[str] | None = "4f7c2d9a1e63"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SUPPORTED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
PREPROCESSING_VERSION = "infera-clean-v1"


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_doc_version_id_org",
        "document_versions",
        ["id", "organization_id"],
        schema="infera",
    )

    op.create_table(
        "indexing_configurations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column(
            "chunking_strategy",
            sa.String(length=20),
            server_default="FIXED_SIZE",
            nullable=False,
        ),
        sa.Column("chunk_size", sa.Integer(), server_default="200", nullable=False),
        sa.Column("chunk_overlap", sa.Integer(), server_default="40", nullable=False),
        sa.Column(
            "embedding_model",
            sa.String(length=255),
            server_default=SUPPORTED_MODEL,
            nullable=False,
        ),
        sa.Column(
            "embedding_dimensions",
            sa.Integer(),
            server_default="384",
            nullable=False,
        ),
        sa.Column(
            "preprocessing_version",
            sa.String(length=50),
            server_default=PREPROCESSING_VERSION,
            nullable=False,
        ),
        sa.Column(
            "is_default",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=False),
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
        sa.CheckConstraint(
            "chunking_strategy IN ('FIXED_SIZE', 'RECURSIVE')",
            name="ck_indexing_configurations_valid_chunking_strategy",
        ),
        sa.CheckConstraint(
            "chunk_size > 0",
            name="ck_indexing_configurations_positive_chunk_size",
        ),
        sa.CheckConstraint(
            "chunk_overlap >= 0 AND chunk_overlap < chunk_size",
            name="ck_indexing_configurations_valid_chunk_overlap",
        ),
        sa.CheckConstraint(
            f"embedding_model = '{SUPPORTED_MODEL}'",
            name="ck_indexing_configurations_supported_embedding_model",
        ),
        sa.CheckConstraint(
            "embedding_dimensions = 384",
            name="ck_indexing_configurations_supported_embedding_dimensions",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["infera.organizations.id"],
            name="fk_indexing_config_organization",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["infera.profiles.id"],
            name="fk_indexing_config_created_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_indexing_configurations"),
        sa.UniqueConstraint("id", "organization_id", name="uq_indexing_config_id_org"),
        schema="infera",
    )
    op.create_index(
        "uq_indexing_config_default_org",
        "indexing_configurations",
        ["organization_id"],
        unique=True,
        schema="infera",
        postgresql_where=sa.text("is_default IS TRUE"),
    )
    op.create_index(
        "ix_indexing_config_org_created",
        "indexing_configurations",
        ["organization_id", "created_at"],
        schema="infera",
    )

    op.create_table(
        "indexing_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("configuration_id", sa.Uuid(), nullable=False),
        sa.Column(
            "configuration_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "status", sa.String(length=20), server_default="PENDING", nullable=False
        ),
        sa.Column("current_stage", sa.String(length=50), nullable=True),
        sa.Column("total_pages", sa.Integer(), server_default="0", nullable=False),
        sa.Column("extracted_pages", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_chunks", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_embeddings", sa.Integer(), server_default="0", nullable=False),
        sa.Column("extraction_duration_ms", sa.Integer(), nullable=True),
        sa.Column("preprocessing_duration_ms", sa.Integer(), nullable=True),
        sa.Column("chunking_duration_ms", sa.Integer(), nullable=True),
        sa.Column("embedding_duration_ms", sa.Integer(), nullable=True),
        sa.Column("total_duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("error_message", sa.String(length=2000), nullable=True),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'READY', 'FAILED', 'CANCELLED')",
            name="ck_indexing_runs_valid_status",
        ),
        sa.CheckConstraint(
            "total_pages >= 0",
            name="ck_indexing_runs_nonnegative_total_pages",
        ),
        sa.CheckConstraint(
            "extracted_pages >= 0",
            name="ck_indexing_runs_nonnegative_extracted_pages",
        ),
        sa.CheckConstraint(
            "extracted_pages <= total_pages",
            name="ck_indexing_runs_extracted_pages_within_total",
        ),
        sa.CheckConstraint(
            "total_chunks >= 0",
            name="ck_indexing_runs_nonnegative_total_chunks",
        ),
        sa.CheckConstraint(
            "total_embeddings >= 0",
            name="ck_indexing_runs_nonnegative_total_embeddings",
        ),
        sa.CheckConstraint(
            "extraction_duration_ms IS NULL OR extraction_duration_ms >= 0",
            name="ck_indexing_runs_nonnegative_extraction_duration",
        ),
        sa.CheckConstraint(
            "preprocessing_duration_ms IS NULL OR preprocessing_duration_ms >= 0",
            name="ck_indexing_runs_nonnegative_preprocessing_duration",
        ),
        sa.CheckConstraint(
            "chunking_duration_ms IS NULL OR chunking_duration_ms >= 0",
            name="ck_indexing_runs_nonnegative_chunking_duration",
        ),
        sa.CheckConstraint(
            "embedding_duration_ms IS NULL OR embedding_duration_ms >= 0",
            name="ck_indexing_runs_nonnegative_embedding_duration",
        ),
        sa.CheckConstraint(
            "total_duration_ms IS NULL OR total_duration_ms >= 0",
            name="ck_indexing_runs_nonnegative_total_duration",
        ),
        sa.ForeignKeyConstraint(
            ["document_version_id", "organization_id"],
            [
                "infera.document_versions.id",
                "infera.document_versions.organization_id",
            ],
            name="fk_indexing_run_version_org",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["configuration_id", "organization_id"],
            [
                "infera.indexing_configurations.id",
                "infera.indexing_configurations.organization_id",
            ],
            name="fk_indexing_run_config_org",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["infera.profiles.id"],
            name="fk_indexing_run_requested_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_indexing_runs"),
        sa.UniqueConstraint("id", "organization_id", name="uq_indexing_run_id_org"),
        sa.UniqueConstraint(
            "id",
            "document_version_id",
            "organization_id",
            name="uq_indexing_run_version_org",
        ),
        schema="infera",
    )
    op.create_index(
        "ix_indexing_runs_org_created",
        "indexing_runs",
        ["organization_id", "created_at"],
        schema="infera",
    )
    op.create_index(
        "ix_indexing_runs_version_created",
        "indexing_runs",
        ["document_version_id", "created_at"],
        schema="infera",
    )
    op.create_index(
        "ix_indexing_runs_org_status",
        "indexing_runs",
        ["organization_id", "status"],
        schema="infera",
    )

    op.create_table(
        "document_pages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("indexing_run_id", sa.Uuid(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("cleaned_text", sa.Text(), nullable=False),
        sa.Column("character_count", sa.Integer(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("extraction_status", sa.String(length=20), nullable=False),
        sa.Column(
            "extraction_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "page_number > 0", name="ck_document_pages_positive_page_number"
        ),
        sa.CheckConstraint(
            "character_count >= 0",
            name="ck_document_pages_nonnegative_character_count",
        ),
        sa.CheckConstraint(
            "token_count >= 0",
            name="ck_document_pages_nonnegative_token_count",
        ),
        sa.CheckConstraint(
            "extraction_status IN ('EXTRACTED', 'EMPTY', 'IMAGE_ONLY', 'FAILED')",
            name="ck_document_pages_valid_extraction_status",
        ),
        sa.ForeignKeyConstraint(
            ["indexing_run_id", "document_version_id", "organization_id"],
            [
                "infera.indexing_runs.id",
                "infera.indexing_runs.document_version_id",
                "infera.indexing_runs.organization_id",
            ],
            name="fk_document_page_run_version_org",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_pages"),
        sa.UniqueConstraint(
            "indexing_run_id",
            "page_number",
            name="uq_document_page_run_number",
        ),
        schema="infera",
    )
    op.create_index(
        "ix_document_pages_version_run",
        "document_pages",
        ["document_version_id", "indexing_run_id"],
        schema="infera",
    )

    op.create_table(
        "chunks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("indexing_run_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("character_count", sa.Integer(), nullable=False),
        sa.Column("page_start", sa.Integer(), nullable=False),
        sa.Column("page_end", sa.Integer(), nullable=False),
        sa.Column(
            "source_spans",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "chunk_index >= 0",
            name="ck_chunks_nonnegative_chunk_index",
        ),
        sa.CheckConstraint(
            "token_count > 0",
            name="ck_chunks_positive_token_count",
        ),
        sa.CheckConstraint(
            "character_count > 0",
            name="ck_chunks_positive_character_count",
        ),
        sa.CheckConstraint("page_start > 0", name="ck_chunks_positive_page_start"),
        sa.CheckConstraint(
            "page_end >= page_start",
            name="ck_chunks_valid_page_range",
        ),
        sa.ForeignKeyConstraint(
            ["indexing_run_id", "document_version_id", "organization_id"],
            [
                "infera.indexing_runs.id",
                "infera.indexing_runs.document_version_id",
                "infera.indexing_runs.organization_id",
            ],
            name="fk_chunk_run_version_org",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_chunks"),
        sa.UniqueConstraint(
            "indexing_run_id", "chunk_index", name="uq_chunk_run_index"
        ),
        sa.UniqueConstraint("id", "organization_id", name="uq_chunk_id_org"),
        schema="infera",
    )
    op.create_index(
        "ix_chunks_version_run",
        "chunks",
        ["document_version_id", "indexing_run_id"],
        schema="infera",
    )
    op.create_index(
        "ix_chunks_org_hash",
        "chunks",
        ["organization_id", "content_hash"],
        schema="infera",
    )

    op.create_table(
        "chunk_embeddings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_id", sa.Uuid(), nullable=False),
        sa.Column(
            "embedding_model",
            sa.String(length=255),
            server_default=SUPPORTED_MODEL,
            nullable=False,
        ),
        sa.Column(
            "embedding_dimensions", sa.Integer(), server_default="384", nullable=False
        ),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"embedding_model = '{SUPPORTED_MODEL}'",
            name="ck_chunk_embeddings_supported_embedding_model",
        ),
        sa.CheckConstraint(
            "embedding_dimensions = 384",
            name="ck_chunk_embeddings_supported_embedding_dimensions",
        ),
        sa.ForeignKeyConstraint(
            ["chunk_id", "organization_id"],
            ["infera.chunks.id", "infera.chunks.organization_id"],
            name="fk_chunk_embedding_chunk_org",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_chunk_embeddings"),
        sa.UniqueConstraint("chunk_id", name="uq_chunk_embedding_chunk"),
        schema="infera",
    )
    op.create_index(
        "ix_chunk_embeddings_org",
        "chunk_embeddings",
        ["organization_id"],
        schema="infera",
    )

    op.create_table(
        "indexing_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("indexing_run_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default="QUEUED", nullable=False
        ),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("locked_by", sa.String(length=255), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=2000), nullable=True),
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
        sa.CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="ck_indexing_jobs_valid_status",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="ck_indexing_jobs_nonnegative_attempt_count",
        ),
        sa.CheckConstraint(
            "max_attempts > 0",
            name="ck_indexing_jobs_positive_max_attempts",
        ),
        sa.CheckConstraint(
            "attempt_count <= max_attempts",
            name="ck_indexing_jobs_attempts_within_limit",
        ),
        sa.ForeignKeyConstraint(
            ["indexing_run_id", "organization_id"],
            [
                "infera.indexing_runs.id",
                "infera.indexing_runs.organization_id",
            ],
            name="fk_indexing_job_run_org",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_indexing_jobs"),
        sa.UniqueConstraint("indexing_run_id", name="uq_indexing_job_run"),
        schema="infera",
    )
    op.create_index(
        "ix_indexing_jobs_status_available",
        "indexing_jobs",
        ["status", "available_at"],
        schema="infera",
    )
    op.create_index(
        "ix_indexing_jobs_org_created",
        "indexing_jobs",
        ["organization_id", "created_at"],
        schema="infera",
    )

    op.execute(
        sa.text(
            """
            INSERT INTO infera.indexing_configurations (
                id, organization_id, name, chunking_strategy, chunk_size,
                chunk_overlap, embedding_model, embedding_dimensions,
                preprocessing_version, is_default, created_by
            )
            SELECT
                gen_random_uuid(), organization.id, 'Default',
                'FIXED_SIZE', 200, 40, :model, 384, :preprocessing, TRUE,
                creator.profile_id
            FROM infera.organizations AS organization
            CROSS JOIN LATERAL (
                SELECT candidates.profile_id
                FROM (
                    SELECT profile_id, 0 AS priority
                    FROM infera.memberships
                    WHERE organization_id = organization.id
                      AND is_active IS TRUE
                      AND role = 'ADMIN'
                    UNION ALL
                    SELECT profile_id, 1 AS priority
                    FROM infera.memberships
                    WHERE organization_id = organization.id
                      AND NOT EXISTS (
                          SELECT 1
                          FROM infera.memberships AS active_admin
                          WHERE active_admin.organization_id = organization.id
                            AND active_admin.is_active IS TRUE
                            AND active_admin.role = 'ADMIN'
                      )
                    UNION ALL
                    SELECT profile.id, 2 AS priority
                    FROM infera.profiles AS profile
                    WHERE NOT EXISTS (
                        SELECT 1
                        FROM infera.memberships AS any_membership
                        WHERE any_membership.organization_id = organization.id
                    )
                ) AS candidates
                ORDER BY candidates.priority, candidates.profile_id
                LIMIT 1
            ) AS creator
            """
        ).bindparams(model=SUPPORTED_MODEL, preprocessing=PREPROCESSING_VERSION)
    )


def downgrade() -> None:
    op.drop_index(
        "ix_indexing_jobs_org_created",
        table_name="indexing_jobs",
        schema="infera",
    )
    op.drop_index(
        "ix_indexing_jobs_status_available",
        table_name="indexing_jobs",
        schema="infera",
    )
    op.drop_table("indexing_jobs", schema="infera")

    op.drop_index(
        "ix_chunk_embeddings_org",
        table_name="chunk_embeddings",
        schema="infera",
    )
    op.drop_table("chunk_embeddings", schema="infera")

    op.drop_index("ix_chunks_org_hash", table_name="chunks", schema="infera")
    op.drop_index("ix_chunks_version_run", table_name="chunks", schema="infera")
    op.drop_table("chunks", schema="infera")

    op.drop_index(
        "ix_document_pages_version_run",
        table_name="document_pages",
        schema="infera",
    )
    op.drop_table("document_pages", schema="infera")

    op.drop_index(
        "ix_indexing_runs_org_status",
        table_name="indexing_runs",
        schema="infera",
    )
    op.drop_index(
        "ix_indexing_runs_version_created",
        table_name="indexing_runs",
        schema="infera",
    )
    op.drop_index(
        "ix_indexing_runs_org_created",
        table_name="indexing_runs",
        schema="infera",
    )
    op.drop_table("indexing_runs", schema="infera")

    op.drop_index(
        "ix_indexing_config_org_created",
        table_name="indexing_configurations",
        schema="infera",
    )
    op.drop_index(
        "uq_indexing_config_default_org",
        table_name="indexing_configurations",
        schema="infera",
    )
    op.drop_table("indexing_configurations", schema="infera")
    op.drop_constraint(
        "uq_doc_version_id_org",
        "document_versions",
        schema="infera",
        type_="unique",
    )
