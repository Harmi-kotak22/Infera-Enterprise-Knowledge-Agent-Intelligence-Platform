"""add embedding worker support

Revision ID: 8c41d6a2f930
Revises: 73a1c9e4b502
Create Date: 2026-12-14 06:10:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8c41d6a2f930"
down_revision: str | Sequence[str] | None = "73a1c9e4b502"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "indexing_runs",
        sa.Column("total_tokens", sa.Integer(), server_default="0", nullable=False),
        schema="infera",
    )
    op.add_column(
        "indexing_runs",
        sa.Column("download_duration_ms", sa.Integer(), nullable=True),
        schema="infera",
    )
    op.add_column(
        "indexing_runs",
        sa.Column("model_revision", sa.String(length=255), nullable=True),
        schema="infera",
    )
    op.add_column(
        "indexing_runs",
        sa.Column("tokenizer_revision", sa.String(length=255), nullable=True),
        schema="infera",
    )
    op.create_check_constraint(
        "nonnegative_total_tokens",
        "indexing_runs",
        "total_tokens >= 0",
        schema="infera",
    )
    op.create_check_constraint(
        "nonnegative_download_duration",
        "indexing_runs",
        "download_duration_ms IS NULL OR download_duration_ms >= 0",
        schema="infera",
    )
    op.execute(
        """
        DO $migration$
        DECLARE
            extension_version text;
            extension_schema text;
        BEGIN
            SELECT extension.extversion, namespace.nspname
              INTO extension_version, extension_schema
              FROM pg_extension AS extension
              JOIN pg_namespace AS namespace
                ON namespace.oid = extension.extnamespace
             WHERE extension.extname = 'vector';
            IF extension_version IS NOT NULL
               AND string_to_array(extension_version, '.')::int[] >= ARRAY[0, 5, 0] THEN
                EXECUTE format(
                    'CREATE INDEX IF NOT EXISTS ix_chunk_embeddings_hnsw_cosine '
                    || 'ON infera.chunk_embeddings USING hnsw '
                    || '(embedding %I.vector_cosine_ops)',
                    extension_schema
                );
            END IF;
        END;
        $migration$
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP INDEX IF EXISTS infera.ix_chunk_embeddings_hnsw_cosine"
    )
    op.drop_constraint(
        "ck_indexing_runs_nonnegative_total_tokens",
        "indexing_runs",
        schema="infera",
        type_="check",
    )
    op.drop_constraint(
        "ck_indexing_runs_nonnegative_download_duration",
        "indexing_runs",
        schema="infera",
        type_="check",
    )
    op.drop_column("indexing_runs", "tokenizer_revision", schema="infera")
    op.drop_column("indexing_runs", "model_revision", schema="infera")
    op.drop_column("indexing_runs", "download_duration_ms", schema="infera")
    op.drop_column("indexing_runs", "total_tokens", schema="infera")
