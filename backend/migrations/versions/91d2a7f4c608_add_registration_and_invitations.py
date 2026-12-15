"""add organization approvals and invitations

Revision ID: 91d2a7f4c608
Revises: 2dd63a48e424
Create Date: 2026-12-10 11:45:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "91d2a7f4c608"
down_revision: str | Sequence[str] | None = "2dd63a48e424"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "profiles",
        sa.Column("email", sa.String(length=320), nullable=True),
        schema="infera",
    )
    op.create_index(
        op.f("ix_infera_profiles_email"),
        "profiles",
        ["email"],
        unique=False,
        schema="infera",
    )
    op.execute(
        """
        UPDATE infera.profiles AS p
        SET email = lower(auth_user.email)
        FROM auth.users AS auth_user
        WHERE p.id = auth_user.id AND auth_user.email IS NOT NULL
        """
    )

    op.create_table(
        "platform_admins",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["infera.profiles.id"],
            name=op.f("fk_platform_admins_profile_id_profiles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_admins")),
        sa.UniqueConstraint("profile_id", name=op.f("uq_platform_admins_profile_id")),
        schema="infera",
    )

    op.create_table(
        "organization_registration_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("organization_name", sa.String(length=255), nullable=False),
        sa.Column("organization_domain", sa.String(length=253), nullable=False),
        sa.Column("organization_website", sa.String(length=2048), nullable=True),
        sa.Column(
            "status", sa.String(length=20), server_default="PENDING", nullable=False
        ),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.String(length=2000), nullable=True),
        sa.Column("approved_organization_id", sa.Uuid(), nullable=True),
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
            "status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name=op.f("ck_organization_registration_requests_valid_status"),
        ),
        sa.ForeignKeyConstraint(
            ["approved_organization_id"],
            ["infera.organizations.id"],
            name=op.f(
                "fk_organization_registration_requests_approved_organization_id_organizations"
            ),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["infera.profiles.id"],
            name=op.f("fk_organization_registration_requests_requested_by_profiles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["infera.profiles.id"],
            name=op.f("fk_organization_registration_requests_reviewed_by_profiles"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint(
            "id", name=op.f("pk_organization_registration_requests")
        ),
        sa.UniqueConstraint(
            "approved_organization_id",
            name=op.f("uq_organization_registration_requests_approved_organization_id"),
        ),
        schema="infera",
    )
    op.create_index(
        "ix_org_registration_status_created",
        "organization_registration_requests",
        ["status", "created_at"],
        unique=False,
        schema="infera",
    )
    op.create_index(
        op.f("ix_infera_organization_registration_requests_requested_by"),
        "organization_registration_requests",
        ["requested_by"],
        unique=False,
        schema="infera",
    )
    op.create_index(
        "uq_org_registration_pending_by_requester",
        "organization_registration_requests",
        ["requested_by"],
        unique=True,
        schema="infera",
        postgresql_where=sa.text("status = 'PENDING'"),
    )

    op.create_table(
        "organization_invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("invited_by", sa.Uuid(), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default="PENDING", nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_by", sa.Uuid(), nullable=True),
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
            "role IN ('ADMIN', 'MEMBER')",
            name=op.f("ck_organization_invitations_valid_role"),
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'ACCEPTED', 'REVOKED', 'EXPIRED')",
            name=op.f("ck_organization_invitations_valid_status"),
        ),
        sa.ForeignKeyConstraint(
            ["accepted_by"],
            ["infera.profiles.id"],
            name=op.f("fk_organization_invitations_accepted_by_profiles"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["invited_by"],
            ["infera.profiles.id"],
            name=op.f("fk_organization_invitations_invited_by_profiles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["infera.organizations.id"],
            name=op.f("fk_organization_invitations_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_organization_invitations")),
        sa.UniqueConstraint(
            "token_hash", name=op.f("uq_organization_invitations_token_hash")
        ),
        schema="infera",
    )
    op.create_index(
        op.f("ix_infera_organization_invitations_organization_id"),
        "organization_invitations",
        ["organization_id"],
        unique=False,
        schema="infera",
    )
    op.create_index(
        "ix_org_invitations_status_expires",
        "organization_invitations",
        ["status", "expires_at"],
        unique=False,
        schema="infera",
    )
    op.create_index(
        "uq_org_invitation_pending_email",
        "organization_invitations",
        ["organization_id", "email"],
        unique=True,
        schema="infera",
        postgresql_where=sa.text("status = 'PENDING'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_org_invitation_pending_email",
        table_name="organization_invitations",
        schema="infera",
    )
    op.drop_index(
        "ix_org_invitations_status_expires",
        table_name="organization_invitations",
        schema="infera",
    )
    op.drop_index(
        op.f("ix_infera_organization_invitations_organization_id"),
        table_name="organization_invitations",
        schema="infera",
    )
    op.drop_table("organization_invitations", schema="infera")

    op.drop_index(
        "uq_org_registration_pending_by_requester",
        table_name="organization_registration_requests",
        schema="infera",
    )
    op.drop_index(
        "ix_org_registration_status_created",
        table_name="organization_registration_requests",
        schema="infera",
    )
    op.drop_index(
        op.f("ix_infera_organization_registration_requests_requested_by"),
        table_name="organization_registration_requests",
        schema="infera",
    )
    op.drop_table("organization_registration_requests", schema="infera")
    op.drop_table("platform_admins", schema="infera")
    op.drop_index(
        op.f("ix_infera_profiles_email"),
        table_name="profiles",
        schema="infera",
    )
    op.drop_column("profiles", "email", schema="infera")
