"""create document foundation

Revision ID: 4f7c2d9a1e63
Revises: 91d2a7f4c608
Create Date: 2026-12-11 22:40:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "4f7c2d9a1e63"
down_revision: str | Sequence[str] | None = "91d2a7f4c608"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_memberships_id_org",
        "memberships",
        ["id", "organization_id"],
        schema="infera",
    )

    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.String(length=2000), nullable=True),
        sa.Column("category", sa.String(length=100), nullable=True),
        sa.Column(
            "tags",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "visibility",
            sa.String(length=20),
            server_default="ORGANIZATION",
            nullable=False,
        ),
        sa.Column(
            "lifecycle_status",
            sa.String(length=30),
            server_default="ACTIVE",
            nullable=False,
        ),
        sa.Column("current_version_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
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
            "visibility IN ('ORGANIZATION', 'RESTRICTED')",
            name="ck_documents_valid_visibility",
        ),
        sa.CheckConstraint(
            "lifecycle_status IN ('ACTIVE', 'ARCHIVED', 'DELETION_PENDING')",
            name="ck_documents_valid_lifecycle_status",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["infera.organizations.id"],
            name="fk_documents_organization_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["infera.profiles.id"],
            name="fk_documents_created_by",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["archived_by"],
            ["infera.profiles.id"],
            name="fk_documents_archived_by",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_documents"),
        sa.UniqueConstraint("id", "organization_id", name="uq_documents_id_org"),
        schema="infera",
    )
    op.create_index(
        "ix_documents_org_lifecycle_updated",
        "documents",
        ["organization_id", "lifecycle_status", "updated_at"],
        schema="infera",
    )
    op.create_index(
        "ix_documents_org_visibility",
        "documents",
        ["organization_id", "visibility"],
        schema="infera",
    )

    op.create_table(
        "document_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("storage_path", sa.String(length=1024), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("change_notes", sa.String(length=2000), nullable=True),
        sa.Column(
            "processing_status",
            sa.String(length=20),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column("processing_error", sa.String(length=2000), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "version_number > 0", name="ck_document_versions_positive_version_number"
        ),
        sa.CheckConstraint(
            "file_size_bytes > 0", name="ck_document_versions_positive_file_size"
        ),
        sa.CheckConstraint(
            "page_count > 0", name="ck_document_versions_positive_page_count"
        ),
        sa.CheckConstraint(
            "processing_status IN ('PENDING', 'PROCESSING', 'READY', 'FAILED')",
            name="ck_document_versions_valid_processing_status",
        ),
        sa.ForeignKeyConstraint(
            ["document_id", "organization_id"],
            ["infera.documents.id", "infera.documents.organization_id"],
            name="fk_doc_versions_document_org",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by"],
            ["infera.profiles.id"],
            name="fk_doc_versions_uploaded_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_versions"),
        sa.UniqueConstraint(
            "document_id", "version_number", name="uq_doc_version_number"
        ),
        sa.UniqueConstraint(
            "document_id", "id", name="uq_doc_version_document_id"
        ),
        sa.UniqueConstraint(
            "organization_id", "content_hash", name="uq_doc_version_org_hash"
        ),
        sa.UniqueConstraint("storage_path", name="uq_doc_version_storage_path"),
        schema="infera",
    )
    op.create_index(
        "ix_doc_versions_org_hash",
        "document_versions",
        ["organization_id", "content_hash"],
        schema="infera",
    )
    op.create_index(
        "ix_doc_versions_document_created",
        "document_versions",
        ["document_id", "created_at"],
        schema="infera",
    )

    op.create_table(
        "document_permissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("membership_id", sa.Uuid(), nullable=False),
        sa.Column("granted_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["document_id", "organization_id"],
            ["infera.documents.id", "infera.documents.organization_id"],
            name="fk_doc_permissions_document_org",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["membership_id", "organization_id"],
            ["infera.memberships.id", "infera.memberships.organization_id"],
            name="fk_doc_permissions_membership_org",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["granted_by"],
            ["infera.profiles.id"],
            name="fk_doc_permissions_granted_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_permissions"),
        sa.UniqueConstraint(
            "document_id", "membership_id", name="uq_doc_permission_member"
        ),
        schema="infera",
    )
    op.create_index(
        "ix_doc_permissions_membership",
        "document_permissions",
        ["membership_id"],
        schema="infera",
    )

    op.create_table(
        "document_activities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("document_version_id", sa.Uuid(), nullable=True),
        sa.Column("actor_profile_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column(
            "details",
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
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["infera.organizations.id"],
            name="fk_doc_activities_organization",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["infera.documents.id"],
            name="fk_doc_activities_document",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["document_version_id"],
            ["infera.document_versions.id"],
            name="fk_doc_activities_version",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["actor_profile_id"],
            ["infera.profiles.id"],
            name="fk_doc_activities_actor",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_activities"),
        schema="infera",
    )
    op.create_index(
        "ix_doc_activities_org_created",
        "document_activities",
        ["organization_id", "created_at"],
        schema="infera",
    )
    op.create_index(
        "ix_doc_activities_document_created",
        "document_activities",
        ["document_id", "created_at"],
        schema="infera",
    )

    op.create_foreign_key(
        "fk_documents_current_version",
        "documents",
        "document_versions",
        ["id", "current_version_id"],
        ["document_id", "id"],
        source_schema="infera",
        referent_schema="infera",
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_documents_current_version",
        "documents",
        schema="infera",
        type_="foreignkey",
    )
    op.drop_index(
        "ix_doc_activities_document_created",
        table_name="document_activities",
        schema="infera",
    )
    op.drop_index(
        "ix_doc_activities_org_created",
        table_name="document_activities",
        schema="infera",
    )
    op.drop_table("document_activities", schema="infera")
    op.drop_index(
        "ix_doc_permissions_membership",
        table_name="document_permissions",
        schema="infera",
    )
    op.drop_table("document_permissions", schema="infera")
    op.drop_index(
        "ix_doc_versions_document_created",
        table_name="document_versions",
        schema="infera",
    )
    op.drop_index(
        "ix_doc_versions_org_hash",
        table_name="document_versions",
        schema="infera",
    )
    op.drop_table("document_versions", schema="infera")
    op.drop_index(
        "ix_documents_org_visibility", table_name="documents", schema="infera"
    )
    op.drop_index(
        "ix_documents_org_lifecycle_updated",
        table_name="documents",
        schema="infera",
    )
    op.drop_table("documents", schema="infera")
    op.drop_constraint(
        "uq_memberships_id_org", "memberships", schema="infera", type_="unique"
    )
