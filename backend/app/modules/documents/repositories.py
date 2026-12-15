import uuid
from typing import Any

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.modules.documents.authorization import (
    DocumentAccess,
    document_visibility_filter,
)
from app.modules.documents.models import (
    Document,
    DocumentActivity,
    DocumentPermission,
    DocumentVersion,
)
from app.modules.identity.models import Membership, Profile


def document_rows_statement(
    access: DocumentAccess,
    *,
    search: str | None = None,
    category: str | None = None,
    visibility: str | None = None,
    processing_status: str | None = None,
    lifecycle_status: str | None = None,
):
    creator = aliased(Profile)
    uploader = aliased(Profile)
    statement = (
        select(Document, DocumentVersion, creator, uploader)
        .select_from(Document)
        .outerjoin(
            DocumentVersion,
            (DocumentVersion.id == Document.current_version_id)
            & (DocumentVersion.document_id == Document.id),
        )
        .join(creator, creator.id == Document.created_by)
        .outerjoin(uploader, uploader.id == DocumentVersion.uploaded_by)
        .where(*document_visibility_filter(access))
    )
    if lifecycle_status is None:
        statement = statement.where(Document.lifecycle_status == "ACTIVE")
    elif access.is_admin:
        statement = statement.where(Document.lifecycle_status == lifecycle_status)
    if visibility:
        statement = statement.where(Document.visibility == visibility)
    if category:
        statement = statement.where(Document.category == category)
    if processing_status:
        statement = statement.where(
            DocumentVersion.processing_status == processing_status
        )
    if search:
        pattern = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                Document.title.ilike(pattern),
                Document.description.ilike(pattern),
                Document.category.ilike(pattern),
                cast(Document.tags, String).ilike(pattern),
                DocumentVersion.original_filename.ilike(pattern),
            )
        )
    return statement, creator, uploader


def count_document_rows(db: Session, statement) -> int:
    count_statement = select(func.count()).select_from(
        statement.order_by(None).subquery()
    )
    return int(db.scalar(count_statement) or 0)


def get_document_row(
    db: Session,
    access: DocumentAccess,
    document_id: uuid.UUID,
):
    statement, _, _ = document_rows_statement(access)
    return db.execute(
        statement.where(Document.id == document_id)
    ).first()


def find_duplicate(
    db: Session, access: DocumentAccess, content_hash: str
) -> tuple[Document, DocumentVersion] | None:
    statement = (
        select(Document, DocumentVersion)
        .join(
            DocumentVersion,
            (DocumentVersion.document_id == Document.id)
            & (DocumentVersion.organization_id == Document.organization_id),
        )
        .where(
            *document_visibility_filter(access),
            DocumentVersion.organization_id == access.organization_id,
            DocumentVersion.content_hash == content_hash,
        )
        .limit(1)
    )
    result = db.execute(statement).first()
    return (result[0], result[1]) if result else None


def find_duplicate_in_organization(
    db: Session,
    organization_id: uuid.UUID,
    content_hash: str,
) -> tuple[Document, DocumentVersion] | None:
    statement = (
        select(Document, DocumentVersion)
        .join(
            DocumentVersion,
            (DocumentVersion.document_id == Document.id)
            & (DocumentVersion.organization_id == Document.organization_id),
        )
        .where(
            Document.organization_id == organization_id,
            DocumentVersion.content_hash == content_hash,
        )
        .limit(1)
    )
    result = db.execute(statement).first()
    return (result[0], result[1]) if result else None


def get_document_for_update(
    db: Session,
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
) -> Document | None:
    return db.scalar(
        select(Document)
        .where(
            Document.id == document_id,
            Document.organization_id == organization_id,
        )
        .with_for_update()
    )


def list_version_rows(
    db: Session,
    access: DocumentAccess,
    document_id: uuid.UUID,
    *,
    offset: int,
    limit: int,
):
    statement = (
        select(
            DocumentVersion,
            Profile.display_name,
            Document.current_version_id,
        )
        .join(Document, Document.id == DocumentVersion.document_id)
        .join(Profile, Profile.id == DocumentVersion.uploaded_by)
        .where(
            Document.id == document_id,
            DocumentVersion.document_id == Document.id,
            DocumentVersion.organization_id == access.organization_id,
            *document_visibility_filter(access),
        )
    )
    total = int(
        db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    )
    rows = db.execute(
        statement.order_by(DocumentVersion.version_number.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return rows, total


def get_version_row(
    db: Session,
    access: DocumentAccess,
    document_id: uuid.UUID,
    version_id: uuid.UUID | None = None,
):
    statement = (
        select(
            Document,
            DocumentVersion,
            Profile.display_name,
        )
        .join(DocumentVersion, DocumentVersion.document_id == Document.id)
        .join(Profile, Profile.id == DocumentVersion.uploaded_by)
        .where(
            Document.id == document_id,
            Document.organization_id == access.organization_id,
            DocumentVersion.organization_id == access.organization_id,
            *document_visibility_filter(access),
        )
    )
    if version_id is None:
        statement = statement.where(
            DocumentVersion.id == Document.current_version_id
        )
    else:
        statement = statement.where(DocumentVersion.id == version_id)
    return db.execute(statement).first()


def list_document_permissions(
    db: Session,
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
):
    return db.execute(
        select(DocumentPermission, Membership, Profile)
        .join(Membership, Membership.id == DocumentPermission.membership_id)
        .join(Profile, Profile.id == Membership.profile_id)
        .where(
            DocumentPermission.document_id == document_id,
            DocumentPermission.organization_id == organization_id,
        )
        .order_by(Profile.display_name, Membership.id)
    ).all()


def list_deletion_pending_documents(
    db: Session,
    organization_id: uuid.UUID,
    *,
    offset: int,
    limit: int,
):
    statement = select(Document).where(
        Document.organization_id == organization_id,
        Document.lifecycle_status == "DELETION_PENDING",
    )
    total = int(
        db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    )
    items = db.scalars(
        statement.order_by(Document.updated_at.desc(), Document.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return items, total


def list_activity_rows(
    db: Session,
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
    *,
    offset: int,
    limit: int,
):
    document_id_text = str(document_id)
    statement = (
        select(DocumentActivity, Profile.display_name)
        .outerjoin(Profile, Profile.id == DocumentActivity.actor_profile_id)
        .where(
            DocumentActivity.organization_id == organization_id,
            (
                (DocumentActivity.document_id == document_id)
                | (
                    DocumentActivity.details["document_id"].as_string()
                    == document_id_text
                )
            ),
        )
    )
    total = int(
        db.scalar(
            select(func.count()).select_from(statement.order_by(None).subquery())
        )
        or 0
    )
    items = db.execute(
        statement.order_by(
            DocumentActivity.created_at.desc(), DocumentActivity.id.desc()
        )
        .offset(offset)
        .limit(limit)
    ).all()
    return items, total


def summary_for_access(
    db: Session, access: DocumentAccess
) -> dict[str, Any]:
    statement = (
        select(
            Document.id,
            Document.lifecycle_status,
            Document.visibility,
            DocumentVersion.processing_status,
        )
        .select_from(Document)
        .outerjoin(
            DocumentVersion,
            (DocumentVersion.id == Document.current_version_id)
            & (DocumentVersion.document_id == Document.id),
        )
        .where(*document_visibility_filter(access))
    )
    rows = db.execute(statement).all()
    active_count = sum(row.lifecycle_status == "ACTIVE" for row in rows)
    archived_count = (
        sum(row.lifecycle_status == "ARCHIVED" for row in rows)
        if access.is_admin
        else 0
    )
    restricted_count = sum(row.visibility == "RESTRICTED" for row in rows)
    processing_counts = {
        "PENDING": 0,
        "PROCESSING": 0,
        "READY": 0,
        "FAILED": 0,
    }
    active_ids = []
    for row in rows:
        if row.lifecycle_status == "ACTIVE":
            active_ids.append(row.id)
            if row.processing_status in processing_counts:
                processing_counts[row.processing_status] += 1

    storage_size = 0
    if active_ids or (access.is_admin and archived_count):
        accessible_ids = [row.id for row in rows]
        retained_size = db.scalar(
            select(func.coalesce(func.sum(DocumentVersion.file_size_bytes), 0))
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(
                Document.id.in_(accessible_ids),
                Document.organization_id == access.organization_id,
                Document.lifecycle_status != "DELETION_PENDING",
            )
        )
        storage_size = int(retained_size or 0)
    return {
        "active_document_count": active_count,
        "archived_document_count": archived_count,
        "processing_status_counts": processing_counts,
        "restricted_document_count": restricted_count,
        "total_retained_storage_bytes": storage_size,
    }

