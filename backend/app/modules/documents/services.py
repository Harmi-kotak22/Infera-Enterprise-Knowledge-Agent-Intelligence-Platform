import hashlib
import logging
import re
import uuid
from pathlib import Path, PurePosixPath

from fastapi import HTTPException, status
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.documents.authorization import (
    DocumentAccess,
    active_membership_ids_for_organization,
    lock_active_memberships_for_organization,
)
from app.modules.documents.models import (
    Document,
    DocumentActivity,
    DocumentPermission,
    DocumentVersion,
)
from app.modules.documents.repositories import find_duplicate, get_document_row
from app.modules.documents.schemas import DocumentRead, DocumentUploadMetadata
from app.modules.documents.storage import (
    DocumentStorageError,
    SupabaseDocumentStorage,
)

logger = logging.getLogger(__name__)
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_filename(filename: str | None) -> str:
    normalized = (filename or "").replace("\\", "/")
    name = PurePosixPath(normalized).name
    name = _CONTROL_CHARACTERS.sub("", name).strip().strip(".")
    if not name:
        name = "document.pdf"
    if len(name) > 255:
        suffix = PurePosixPath(name).suffix[:10]
        name = f"{name[: 255 - len(suffix)]}{suffix}"
    return name


def validate_pdf(file_path: Path, filename: str, mime_type: str | None) -> int:
    if PurePosixPath(filename).suffix.casefold() != ".pdf":
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only PDF files are accepted",
        )
    if mime_type not in {"application/pdf", "application/octet-stream", None}:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="The uploaded file must have a PDF-compatible MIME type",
        )
    if file_path.stat().st_size == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The uploaded PDF is empty",
        )
    with file_path.open("rb") as source:
        header = source.read(1024)
    if b"%PDF-" not in header:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The uploaded file does not have a valid PDF signature",
        )
    try:
        with file_path.open("rb") as source:
            pdf = PdfReader(source, strict=True)
            if pdf.is_encrypted:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Password-protected PDFs are not accepted",
                )
            page_count = len(pdf.pages)
    except (PdfReadError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The PDF is corrupted or unreadable",
        ) from exc
    if page_count < 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The PDF must contain at least one readable page",
        )
    return page_count


def sha256_file(file_path: Path) -> str:
    digest = hashlib.sha256()
    with file_path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def document_read_from_row(row) -> DocumentRead:
    document, version, creator, uploader = row
    current_version = None
    if version is not None:
        current_version = {
            "id": version.id,
            "version_number": version.version_number,
            "original_filename": version.original_filename,
            "file_size_bytes": version.file_size_bytes,
            "page_count": version.page_count,
            "processing_status": version.processing_status,
            "uploaded_by": version.uploaded_by,
            "uploader_name": uploader.display_name if uploader else "Unknown",
            "created_at": version.created_at,
            "change_notes": version.change_notes,
            "is_current": version.id == document.current_version_id,
        }
    return DocumentRead(
        id=document.id,
        title=document.title,
        description=document.description,
        category=document.category,
        tags=document.tags,
        visibility=document.visibility,
        lifecycle_status=document.lifecycle_status,
        created_by=document.created_by,
        creator_name=creator.display_name,
        created_at=document.created_at,
        updated_at=document.updated_at,
        current_version=current_version,
    )


def _duplicate_conflict(
    db: Session,
    access: DocumentAccess,
    content_hash: str,
) -> HTTPException:
    duplicate = find_duplicate(db, access, content_hash)
    detail = {"message": "An identical document already exists in this organization"}
    if duplicate is not None:
        detail["existing_document_id"] = str(duplicate[0].id)
        detail["existing_version_id"] = str(duplicate[1].id)
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


async def _cleanup_storage(storage: SupabaseDocumentStorage, storage_path: str) -> None:
    try:
        await storage.delete(storage_path)
    except DocumentStorageError:
        logger.exception(
            "Orphan document object needs reconciliation: %s", storage_path
        )


async def upload_document(
    db: Session,
    settings: Settings,
    access: DocumentAccess,
    file_path: Path,
    original_filename: str | None,
    mime_type: str | None,
    metadata: DocumentUploadMetadata,
) -> DocumentRead:
    filename = sanitize_filename(original_filename)
    page_count = validate_pdf(file_path, filename, mime_type)
    file_size = file_path.stat().st_size
    content_hash = sha256_file(file_path)

    if metadata.visibility != "RESTRICTED" and metadata.authorized_membership_ids:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Membership grants are only valid for restricted documents",
        )
    valid_memberships = active_membership_ids_for_organization(
        db,
        access.organization_id,
        metadata.authorized_membership_ids,
    )
    if valid_memberships != set(metadata.authorized_membership_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Every restricted-document membership must be active in this organization",
        )

    duplicate = find_duplicate(db, access, content_hash)
    if duplicate is not None:
        db.rollback()
        return_duplicate = _duplicate_conflict(db, access, content_hash)
        raise return_duplicate
    db.rollback()

    document_id = uuid.uuid4()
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
        locked_memberships = lock_active_memberships_for_organization(
            db,
            access.organization_id,
            [access.membership.id, *metadata.authorized_membership_ids],
        )
        active_memberships = {membership.id: membership for membership in locked_memberships}
        active_membership = active_memberships.get(access.membership.id)
        if active_membership is None or active_membership.role != "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Active organization administrator membership is required",
            )
        valid_memberships = set(active_memberships).intersection(
            metadata.authorized_membership_ids
        )
        if valid_memberships != set(metadata.authorized_membership_ids):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A selected member is no longer active in this organization",
            )

        title = metadata.title or PurePosixPath(filename).stem
        document = Document(
            id=document_id,
            organization_id=access.organization_id,
            title=title[:255],
            description=metadata.description,
            category=metadata.category,
            tags=metadata.tags,
            visibility=metadata.visibility,
            lifecycle_status="ACTIVE",
            current_version_id=None,
            created_by=access.profile_id,
        )
        version = DocumentVersion(
            id=version_id,
            document_id=document_id,
            organization_id=access.organization_id,
            version_number=1,
            original_filename=filename,
            mime_type="application/pdf",
            file_size_bytes=file_size,
            content_hash=content_hash,
            storage_path=storage_path,
            page_count=page_count,
            processing_status="PENDING",
            uploaded_by=access.profile_id,
        )
        db.add(document)
        db.flush()
        db.add(version)
        db.flush()
        document.current_version_id = version_id
        for membership_id in metadata.authorized_membership_ids:
            db.add(
                DocumentPermission(
                    document_id=document_id,
                    organization_id=access.organization_id,
                    membership_id=membership_id,
                    granted_by=access.profile_id,
                )
            )
        db.add(
            DocumentActivity(
                organization_id=access.organization_id,
                document_id=document_id,
                document_version_id=version_id,
                actor_profile_id=access.profile_id,
                action="DOCUMENT_UPLOADED",
                details={
                    "document_id": str(document_id),
                    "version_id": str(version_id),
                    "version_number": 1,
                    "file_size_bytes": file_size,
                    "page_count": page_count,
                },
            )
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
        if constraint == "uq_doc_version_org_hash":
            raise _duplicate_conflict(db, access, content_hash) from exc
        logger.exception(
            "Document database finalization failed for storage object %s",
            storage_path,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The document upload could not be finalized",
        ) from exc
    except HTTPException:
        db.rollback()
        await _cleanup_storage(storage, storage_path)
        raise
    except Exception as exc:
        db.rollback()
        await _cleanup_storage(storage, storage_path)
        logger.exception(
            "Document database finalization failed for storage object %s",
            storage_path,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The document upload could not be finalized",
        ) from exc

    row = get_document_row(db, access, document_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The uploaded document could not be loaded",
        )
    return document_read_from_row(row)

