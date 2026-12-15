import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends
from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.modules.documents.models import Document, DocumentPermission
from app.modules.identity.dependencies import (
    ActiveMembership,
    CurrentUser,
)
from app.modules.identity.models import Membership


@dataclass(frozen=True)
class DocumentAccess:
    organization_id: uuid.UUID
    profile_id: uuid.UUID
    membership: Membership

    @property
    def is_admin(self) -> bool:
        return self.membership.role == "ADMIN"


def get_document_access(
    organization_id: uuid.UUID,
    user: CurrentUser,
    membership: ActiveMembership,
) -> DocumentAccess:
    return DocumentAccess(
        organization_id=organization_id,
        profile_id=user.id,
        membership=membership,
    )


DocumentAccessContext = Annotated[DocumentAccess, Depends(get_document_access)]


def document_visibility_filter(access: DocumentAccess):
    base = (
        Document.organization_id == access.organization_id,
        Document.lifecycle_status != "DELETION_PENDING",
    )
    if access.is_admin:
        return base
    granted_to_member = exists(
        select(DocumentPermission.id).where(
            DocumentPermission.document_id == Document.id,
            DocumentPermission.organization_id == access.organization_id,
            DocumentPermission.membership_id == access.membership.id,
        )
    )
    return (
        *base,
        Document.lifecycle_status == "ACTIVE",
        or_(Document.visibility == "ORGANIZATION", granted_to_member),
    )


def authorized_documents_query(access: DocumentAccess):
    return select(Document).where(*document_visibility_filter(access))


def active_membership_ids_for_organization(
    db: Session,
    organization_id: uuid.UUID,
    membership_ids: list[uuid.UUID],
) -> set[uuid.UUID]:
    if not membership_ids:
        return set()
    statement = select(Membership.id).where(
        Membership.id.in_(membership_ids),
        Membership.organization_id == organization_id,
        Membership.is_active.is_(True),
    )
    return set(db.scalars(statement))


def lock_active_memberships_for_organization(
    db: Session,
    organization_id: uuid.UUID,
    membership_ids: list[uuid.UUID],
) -> list[Membership]:
    if not membership_ids:
        return []
    statement = (
        select(Membership)
        .where(
            Membership.organization_id == organization_id,
            Membership.id.in_(membership_ids),
            Membership.is_active.is_(True),
        )
        .order_by(Membership.id)
        .with_for_update()
    )
    return list(db.scalars(statement))
