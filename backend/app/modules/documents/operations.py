import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.documents.authorization import (
    DocumentAccess,
    lock_active_memberships_for_organization,
)
from app.modules.documents.models import (
    Document,
    DocumentActivity,
    DocumentPermission,
    DocumentVersion,
)
from app.modules.documents.repositories import (
    find_duplicate_in_organization,
    get_document_for_update,
    get_document_row,
    get_version_row,
    list_activity_rows,
    list_deletion_pending_documents,
    list_document_permissions,
    list_version_rows,
)
from app.modules.documents.schemas import (
    DocumentActivityPage,
    DocumentActivityRead,
    DocumentDeletionPendingRead,
    DocumentLifecycleRead,
    DocumentMetadataUpdate,
    DocumentPermissionMember,
    DocumentPermissionsRead,
    DocumentPermissionUpdate,
    DocumentRead,
    DocumentVersionPage,
    DocumentVersionRead,
)
from app.modules.documents.services import (
    _cleanup_storage,
    document_read_from_row,
    sanitize_filename,
    sha256_file,
    validate_pdf,
)
from app.modules.documents.storage import (
    DocumentStorageError,
    SupabaseDocumentStorage,
)

logger = logging.getLogger(__name__)


def _lock_admin(db: Session, access: DocumentAccess) -> None:
    rows = lock_active_memberships_for_organization(
        db, access.organization_id, [access.membership.id]
    )
    if not rows or rows[0].profile_id != access.profile_id or rows[0].role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active organization administrator membership is required",
        )


def _lock_document_and_admin(
    db: Session,
    access: DocumentAccess,
    document_id: uuid.UUID,
) -> Document:
    document = get_document_for_update(db, access.organization_id, document_id)
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    _lock_admin(db, access)
    return document


def _record_activity(
    db: Session,
    access: DocumentAccess,
    document_id: uuid.UUID,
    action: str,
    *,
    version_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    activity_details = {"document_id": str(document_id)}
    if version_id is not None:
        activity_details["version_id"] = str(version_id)
    if details:
        activity_details.update(details)
    db.add(
        DocumentActivity(
            organization_id=access.organization_id,
            document_id=document_id,
            document_version_id=version_id,
            actor_profile_id=access.profile_id,
            action=action,
            details=activity_details,
        )
    )


def update_document_metadata(
    db: Session,
    access: DocumentAccess,
    document_id: uuid.UUID,
    request: DocumentMetadataUpdate,
) -> DocumentRead:
    changes = request.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one metadata field must be provided",
        )
    document = _lock_document_and_admin(db, access, document_id)
    if document.lifecycle_status == "DELETION_PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Deletion-pending documents cannot be modified",
        )
    for field, value in changes.items():
        setattr(document, field, value)
    document.updated_at = datetime.now(UTC)
    _record_activity(
        db,
        access,
        document_id,
        "METADATA_UPDATED",
        details={"changed_fields": ",".join(sorted(changes))},
    )
    db.commit()
    row = get_document_row(db, access, document_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The updated document could not be loaded",
        )
    return document_read_from_row(row)


def list_document_versions(
    db: Session,
    access: DocumentAccess,
    document_id: uuid.UUID,
    *,
    page: int,
    page_size: int,
) -> DocumentVersionPage:
    if get_document_row(db, access, document_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    page_rows, total = list_version_rows(
        db,
        access,
        document_id,
        offset=(page - 1) * page_size,
        limit=page_size,
    )
    items = [
        DocumentVersionRead(
            id=version.id,
            document_id=version.document_id,
            version_number=version.version_number,
            is_current=version.id == current_version_id,
            original_filename=version.original_filename,
            file_size_bytes=version.file_size_bytes,
            page_count=version.page_count,
            processing_status=version.processing_status,
            uploaded_by=version.uploaded_by,
            uploader_name=uploader_name,
            created_at=version.created_at,
            change_notes=version.change_notes,
            uploaded_at=version.created_at,
        )
        for version, uploader_name, current_version_id in page_rows
    ]
    return DocumentVersionPage(
        items=items,
        page=page,
        page_size=page_size,
        total=total,
        pages=(total + page_size - 1) // page_size,
    )


def get_document_version(
    db: Session,
    access: DocumentAccess,
    document_id: uuid.UUID,
    version_id: uuid.UUID,
) -> DocumentVersionRead:
    row = get_version_row(db, access, document_id, version_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document version not found",
        )
    document, version, uploader_name = row
    return DocumentVersionRead(
        id=version.id,
        document_id=version.document_id,
        version_number=version.version_number,
        is_current=version.id == document.current_version_id,
        original_filename=version.original_filename,
        file_size_bytes=version.file_size_bytes,
        page_count=version.page_count,
        processing_status=version.processing_status,
        uploaded_by=version.uploaded_by,
        uploader_name=uploader_name,
        created_at=version.created_at,
        change_notes=version.change_notes,
        uploaded_at=version.created_at,
    )


async def upload_document_version(
    db: Session,
    settings: Settings,
    access: DocumentAccess,
    document_id: uuid.UUID,
    file_path: Path,
    original_filename: str | None,
    mime_type: str | None,
    change_notes: str | None,
) -> DocumentVersionRead:
    if not access.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization administrator role required to upload versions",
        )
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == access.organization_id,
        )
    )
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    if document.lifecycle_status == "DELETION_PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Deletion-pending documents cannot be modified",
        )
    if document.lifecycle_status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Archived documents must be restored before uploading a version",
        )

    filename = sanitize_filename(original_filename)
    page_count = validate_pdf(file_path, filename, mime_type)
    file_size = file_path.stat().st_size
    content_hash = sha256_file(file_path)
    if find_duplicate_in_organization(db, access.organization_id, content_hash):
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An identical document version already exists in this organization",
        )
    db.rollback()

    version_id = uuid.uuid4()
    storage_path = (
        f"organizations/{access.organization_id}/documents/{document_id}"
        f"/versions/{version_id}.pdf"
    )
    try:
        storage = SupabaseDocumentStorage(settings)
    except DocumentStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    try:
        await storage.upload(storage_path, file_path)
    except DocumentStorageError as exc:
        await _cleanup_storage(storage, storage_path)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    try:
        document = _lock_document_and_admin(db, access, document_id)
        if document.lifecycle_status == "DELETION_PENDING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Deletion-pending documents cannot be modified",
            )
        if document.lifecycle_status != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Archived documents must be restored before uploading a version",
            )
        duplicate = find_duplicate_in_organization(
            db, access.organization_id, content_hash
        )
        if duplicate is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An identical document version already exists in this organization",
            )
        next_version_number = int(
            db.scalar(
                select(func.coalesce(func.max(DocumentVersion.version_number), 0) + 1)
                .where(DocumentVersion.document_id == document_id)
            )
            or 1
        )
        version = DocumentVersion(
            id=version_id,
            document_id=document_id,
            organization_id=access.organization_id,
            version_number=next_version_number,
            original_filename=filename,
            mime_type="application/pdf",
            file_size_bytes=file_size,
            content_hash=content_hash,
            storage_path=storage_path,
            page_count=page_count,
            change_notes=(change_notes.strip() or None) if change_notes else None,
            processing_status="PENDING",
            uploaded_by=access.profile_id,
        )
        db.add(version)
        db.flush()
        document.current_version_id = version_id
        document.updated_at = datetime.now(UTC)
        _record_activity(
            db,
            access,
            document_id,
            "VERSION_UPLOADED",
            version_id=version_id,
            details={"version_number": next_version_number},
        )
        if settings.INDEXING_AUTO_ENABLED:
            from app.modules.rag.indexing.jobs import enqueue_version

            enqueue_version(
                db,
                settings,
                access.organization_id,
                version_id,
                access.profile_id,
                commit=False,
            )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        await _cleanup_storage(storage, storage_path)
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint in {"uq_doc_version_org_hash", "uq_doc_version_number"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The document version conflicts with an existing version",
            ) from exc
        logger.exception("Document version finalization failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The document version could not be finalized",
        ) from exc
    except HTTPException:
        db.rollback()
        await _cleanup_storage(storage, storage_path)
        raise
    except Exception as exc:
        db.rollback()
        await _cleanup_storage(storage, storage_path)
        logger.exception("Document version finalization failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The document version could not be finalized",
        ) from exc

    return get_document_version(db, access, document_id, version_id)


def get_document_permissions(
    db: Session,
    access: DocumentAccess,
    document_id: uuid.UUID,
) -> DocumentPermissionsRead:
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == access.organization_id,
            Document.lifecycle_status != "DELETION_PENDING",
        )
    )
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    rows = list_document_permissions(db, access.organization_id, document_id)
    return DocumentPermissionsRead(
        document_id=document_id,
        visibility=document.visibility,
        authorized_members=[
            DocumentPermissionMember(
                membership_id=membership.id,
                profile_id=profile.id,
                display_name=profile.display_name,
                is_active=membership.is_active,
                granted_at=permission.created_at,
            )
            for permission, membership, profile in rows
        ],
    )


def update_document_permissions(
    db: Session,
    access: DocumentAccess,
    document_id: uuid.UUID,
    request: DocumentPermissionUpdate,
) -> DocumentPermissionsRead:
    document = get_document_for_update(db, access.organization_id, document_id)
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    if document.lifecycle_status == "DELETION_PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Deletion-pending documents cannot be modified",
        )
    target_ids = (
        request.authorized_membership_ids
        if request.visibility == "RESTRICTED"
        else []
    )
    locked_memberships = lock_active_memberships_for_organization(
        db,
        access.organization_id,
        [access.membership.id, *target_ids],
    )
    active_memberships = {membership.id: membership for membership in locked_memberships}
    admin = active_memberships.get(access.membership.id)
    if admin is None or admin.profile_id != access.profile_id or admin.role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active organization administrator membership is required",
        )
    if set(target_ids) - active_memberships.keys():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Every grant target must be an active member of this organization",
        )

    db.execute(
        delete(DocumentPermission).where(
            DocumentPermission.document_id == document_id,
            DocumentPermission.organization_id == access.organization_id,
        )
    )
    for membership_id in target_ids:
        db.add(
            DocumentPermission(
                document_id=document_id,
                organization_id=access.organization_id,
                membership_id=membership_id,
                granted_by=access.profile_id,
            )
        )
    document.visibility = request.visibility
    document.updated_at = datetime.now(UTC)
    _record_activity(
        db,
        access,
        document_id,
        "PERMISSIONS_UPDATED",
        details={"visibility": request.visibility, "grant_count": len(target_ids)},
    )
    db.commit()
    return get_document_permissions(db, access, document_id)


def archive_document(
    db: Session,
    access: DocumentAccess,
    document_id: uuid.UUID,
) -> DocumentLifecycleRead:
    document = _lock_document_and_admin(db, access, document_id)
    if document.lifecycle_status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only active documents can be archived",
        )
    now = datetime.now(UTC)
    document.lifecycle_status = "ARCHIVED"
    document.archived_by = access.profile_id
    document.archived_at = now
    document.updated_at = now
    from app.modules.rag.indexing.jobs import cancel_document_jobs

    cancel_document_jobs(db, document_id)
    _record_activity(db, access, document_id, "DOCUMENT_ARCHIVED")
    db.commit()
    return DocumentLifecycleRead(
        document_id=document.id,
        lifecycle_status=document.lifecycle_status,
        updated_at=document.updated_at,
    )


def restore_document(
    db: Session,
    access: DocumentAccess,
    document_id: uuid.UUID,
    settings: Settings,
) -> DocumentLifecycleRead:
    document = _lock_document_and_admin(db, access, document_id)
    if document.lifecycle_status != "ARCHIVED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only archived documents can be restored",
        )
    document.lifecycle_status = "ACTIVE"
    document.archived_by = None
    document.archived_at = None
    document.updated_at = datetime.now(UTC)
    from app.modules.rag.indexing.jobs import sync_document_version_statuses
    from app.modules.rag.indexing.repositories import get_default_configuration

    configuration = get_default_configuration(db, access.organization_id)
    if configuration is not None:
        sync_document_version_statuses(
            db,
            access.organization_id,
            configuration,
            settings,
            document_id=document_id,
        )
    _record_activity(db, access, document_id, "DOCUMENT_RESTORED")
    db.commit()
    return DocumentLifecycleRead(
        document_id=document.id,
        lifecycle_status=document.lifecycle_status,
        updated_at=document.updated_at,
    )


def list_pending_deletions(
    db: Session,
    access: DocumentAccess,
    *,
    page: int,
    page_size: int,
) -> tuple[list[DocumentDeletionPendingRead], int]:
    documents, total = list_deletion_pending_documents(
        db,
        access.organization_id,
        offset=(page - 1) * page_size,
        limit=page_size,
    )
    return (
        [
            DocumentDeletionPendingRead(
                id=document.id,
                title=document.title,
                lifecycle_status="DELETION_PENDING",
                updated_at=document.updated_at,
            )
            for document in documents
        ],
        total,
    )


def _matches_deletion_confirmation(
    document: Document,
    confirmation: str | None,
) -> bool:
    if confirmation is None:
        return False
    value = confirmation.strip()
    return value.casefold() == str(document.id).casefold() or value == document.title


async def delete_archived_document(
    db: Session,
    settings: Settings,
    access: DocumentAccess,
    document_id: uuid.UUID,
    *,
    confirmation: str | None,
    retry: bool = False,
) -> None:
    document = get_document_for_update(db, access.organization_id, document_id)
    if document is None and (
        retry
        or (
            confirmation is not None
            and confirmation.strip().casefold() == str(document_id).casefold()
        )
    ):
        _lock_admin(db, access)
        db.rollback()
        return
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    _lock_admin(db, access)
    if document.lifecycle_status == "ARCHIVED":
        if retry or not _matches_deletion_confirmation(document, confirmation):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Confirm deletion with the exact document ID or title",
            )
        document.lifecycle_status = "DELETION_PENDING"
        document.updated_at = datetime.now(UTC)
        from app.modules.rag.indexing.jobs import cancel_document_jobs

        cancel_document_jobs(db, document_id)
        _record_activity(
            db,
            access,
            document_id,
            "DOCUMENT_DELETION_REQUESTED",
        )
        db.commit()
    elif document.lifecycle_status == "DELETION_PENDING":
        if not retry and not _matches_deletion_confirmation(document, confirmation):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Confirm deletion with the exact document ID or title",
            )
        db.commit()
    else:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Archive the document before permanent deletion",
        )

    storage_paths = db.scalars(
        select(DocumentVersion.storage_path).where(
            DocumentVersion.document_id == document_id,
            DocumentVersion.organization_id == access.organization_id,
        )
    ).all()
    failed_paths = []
    if storage_paths:
        try:
            storage = SupabaseDocumentStorage(settings)
        except DocumentStorageError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Deletion is pending because private storage is not configured",
            ) from exc
    for storage_path in storage_paths:
        try:
            await storage.delete(storage_path)
        except DocumentStorageError:
            failed_paths.append(storage_path)
            logger.exception("Storage cleanup failed during document deletion")
    if failed_paths:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Deletion remains pending; retry cleanup after storage is available",
        )

    document = get_document_for_update(db, access.organization_id, document_id)
    if document is None and (
        retry
        or (
            confirmation is not None
            and confirmation.strip().casefold() == str(document_id).casefold()
        )
    ):
        _lock_admin(db, access)
        db.rollback()
        return
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    _lock_admin(db, access)
    if document.lifecycle_status != "DELETION_PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document is no longer pending deletion",
        )
    document.current_version_id = None
    db.flush()
    _record_activity(
        db,
        access,
        document_id,
        "DOCUMENT_DELETED",
    )
    db.delete(document)
    db.commit()


def get_document_activity(
    db: Session,
    access: DocumentAccess,
    document_id: uuid.UUID,
    *,
    page: int,
    page_size: int,
) -> DocumentActivityPage:
    rows, total = list_activity_rows(
        db,
        access.organization_id,
        document_id,
        offset=(page - 1) * page_size,
        limit=page_size,
    )
    allowed_detail_keys = {
        "version_number",
        "file_size_bytes",
        "page_count",
        "visibility",
        "grant_count",
        "changed_fields",
        "document_id",
        "version_id",
    }
    items = []
    for activity, actor_name in rows:
        details = {
            key: value
            for key, value in activity.details.items()
            if key in allowed_detail_keys and isinstance(value, (str, int, type(None)))
        }
        linked_document_id = activity.document_id
        if linked_document_id is None and activity.details.get("document_id"):
            try:
                linked_document_id = uuid.UUID(activity.details["document_id"])
            except (TypeError, ValueError):
                linked_document_id = None
        version_id = activity.document_version_id
        if version_id is None and activity.details.get("version_id"):
            try:
                version_id = uuid.UUID(activity.details["version_id"])
            except (TypeError, ValueError):
                version_id = None
        items.append(
            DocumentActivityRead(
                action=activity.action,
                actor_profile_id=activity.actor_profile_id,
                actor_name=actor_name,
                document_id=linked_document_id,
                document_version_id=version_id,
                created_at=activity.created_at,
                details=details,
            )
        )
    return DocumentActivityPage(
        items=items,
        page=page,
        page_size=page_size,
        total=total,
        pages=(total + page_size - 1) // page_size,
    )
