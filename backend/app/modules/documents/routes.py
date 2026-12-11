import json
import tempfile
import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.modules.documents.authorization import DocumentAccessContext
from app.modules.documents.models import Document, DocumentVersion
from app.modules.documents.repositories import (
    count_document_rows,
    document_rows_statement,
    get_document_row,
    summary_for_access,
)
from app.modules.documents.schemas import (
    BatchDocumentUploadResult,
    DocumentPage,
    DocumentRead,
    DocumentSummary,
    DocumentUploadFailure,
    DocumentUploadMetadata,
    DocumentUploadSuccess,
)
from app.modules.documents.services import (
    document_read_from_row,
    sanitize_filename,
    upload_document,
)
from app.modules.identity.dependencies import DatabaseSession

router = APIRouter(
    prefix="/organizations/{organization_id}/documents",
    tags=["Organization documents"],
)


def _metadata_list(raw_metadata: str, file_count: int) -> list[object]:
    try:
        parsed = json.loads(raw_metadata)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The metadata form field must contain valid JSON",
        ) from exc
    if file_count == 1 and isinstance(parsed, dict):
        return [parsed]
    if isinstance(parsed, list) and len(parsed) == file_count:
        return parsed
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="Metadata must be one JSON object per file, in the same order as files",
    )


def _validation_message(error: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
        for item in error.errors()
    )


def _failure(
    filename: str,
    status_code: int,
    message: str,
    detail: object | None = None,
) -> DocumentUploadFailure:
    existing_document_id = None
    existing_version_id = None
    if isinstance(detail, dict):
        message = str(detail.get("message", message))
        existing_document_id = detail.get("existing_document_id")
        existing_version_id = detail.get("existing_version_id")
    elif isinstance(detail, str):
        message = detail
    return DocumentUploadFailure(
        filename=filename,
        status_code=status_code,
        message=message,
        existing_document_id=existing_document_id,
        existing_version_id=existing_version_id,
    )


async def _stage_files(
    files: list[UploadFile],
    temp_dir: Path,
    settings: Settings,
) -> list[tuple[Path, int]]:
    if not files:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one PDF file is required",
        )
    if len(files) > settings.DOCUMENTS_MAX_BATCH_FILES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=(
                f"A batch may contain at most "
                f"{settings.DOCUMENTS_MAX_BATCH_FILES} files"
            ),
        )

    staged: list[tuple[Path, int]] = []
    total_size = 0
    for index, upload in enumerate(files):
        path = temp_dir / f"{index}.upload"
        size = 0
        with path.open("wb") as target:
            while chunk := await upload.read(64 * 1024):
                size += len(chunk)
                total_size += len(chunk)
                if size > settings.DOCUMENTS_MAX_FILE_SIZE_BYTES:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"{sanitize_filename(upload.filename)} exceeds the per-file size limit",
                    )
                if total_size > settings.DOCUMENTS_MAX_BATCH_SIZE_BYTES:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="The batch exceeds the total upload size limit",
                    )
                target.write(chunk)
        staged.append((path, size))
    return staged


async def _close_uploads(files: list[UploadFile]) -> None:
    for upload in files:
        await upload.close()


async def _process_upload(
    db,
    settings: Settings,
    access: DocumentAccessContext,
    file: UploadFile,
    path: Path,
    metadata_value: object,
) -> DocumentUploadSuccess | DocumentUploadFailure:
    filename = sanitize_filename(file.filename)
    try:
        metadata = DocumentUploadMetadata.model_validate(metadata_value)
    except ValidationError as exc:
        return _failure(filename, 422, _validation_message(exc))
    try:
        document = await upload_document(
            db,
            settings,
            access,
            path,
            file.filename,
            file.content_type,
            metadata,
        )
        return DocumentUploadSuccess(document=document)
    except HTTPException as exc:
        return _failure(filename, exc.status_code, "Document upload failed", exc.detail)


@router.post(
    "/upload",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
)
async def upload_single_document(
    access: DocumentAccessContext,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
    files: Annotated[list[UploadFile], File()],
    metadata: Annotated[str, Form()] = "{}",
) -> DocumentRead:
    if not access.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization administrator role required to upload documents",
        )
    if len(files) != 1:
        await _close_uploads(files)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Single upload requires exactly one file in the 'files' field",
        )
    try:
        values = _metadata_list(metadata, 1)
        try:
            parsed_metadata = DocumentUploadMetadata.model_validate(values[0])
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=exc.errors(),
            ) from exc
        with tempfile.TemporaryDirectory(prefix="infera-document-") as directory:
            staged = await _stage_files(files, Path(directory), settings)
            result = await upload_document(
                db,
                settings,
                access,
                staged[0][0],
                files[0].filename,
                files[0].content_type,
                parsed_metadata,
            )
        return result
    finally:
        await _close_uploads(files)


@router.post(
    "/upload/batch",
    response_model=BatchDocumentUploadResult,
    status_code=status.HTTP_200_OK,
)
async def upload_document_batch(
    access: DocumentAccessContext,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
    files: Annotated[list[UploadFile], File()],
    metadata: Annotated[str, Form()] = "[]",
) -> BatchDocumentUploadResult:
    if not access.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization administrator role required to upload documents",
        )
    try:
        metadata_values = _metadata_list(metadata, len(files))
        with tempfile.TemporaryDirectory(prefix="infera-document-batch-") as directory:
            staged = await _stage_files(files, Path(directory), settings)
            results = []
            for upload, metadata_value, (path, _) in zip(
                files, metadata_values, staged, strict=True
            ):
                result = await _process_upload(
                    db,
                    settings,
                    access,
                    upload,
                    path,
                    metadata_value,
                )
                results.append(result)
        succeeded = sum(result.success for result in results)
        return BatchDocumentUploadResult(
            results=results,
            succeeded=succeeded,
            failed=len(results) - succeeded,
        )
    finally:
        await _close_uploads(files)


@router.get("/summary", response_model=DocumentSummary)
def document_summary(
    access: DocumentAccessContext,
    db: DatabaseSession,
) -> DocumentSummary:
    return DocumentSummary(**summary_for_access(db, access))


@router.get("", response_model=DocumentPage)
def list_documents(
    access: DocumentAccessContext,
    db: DatabaseSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=255)] = None,
    category: Annotated[str | None, Query(max_length=100)] = None,
    visibility: Literal["ORGANIZATION", "RESTRICTED"] | None = None,
    processing_status: Literal["PENDING", "PROCESSING", "READY", "FAILED"] | None = None,
    lifecycle_status: Literal["ACTIVE", "ARCHIVED", "DELETION_PENDING"] | None = None,
    sort_by: Literal["title", "created_at", "updated_at", "file_size"] = "updated_at",
    sort_order: Literal["asc", "desc"] = "desc",
) -> DocumentPage:
    if lifecycle_status == "DELETION_PENDING":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Documents pending deletion are not available in the library",
        )
    if (
        lifecycle_status is not None
        and lifecycle_status != "ACTIVE"
        and not access.is_admin
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only organization administrators may filter archived documents",
        )
    statement, _, _ = document_rows_statement(
        access,
        search=search,
        category=category,
        visibility=visibility,
        processing_status=processing_status,
        lifecycle_status=lifecycle_status,
    )
    total = count_document_rows(db, statement)
    sort_column = {
        "title": Document.title,
        "created_at": Document.created_at,
        "updated_at": Document.updated_at,
        "file_size": DocumentVersion.file_size_bytes,
    }[sort_by]
    ordering = sort_column.asc() if sort_order == "asc" else sort_column.desc()
    tie_breaker = Document.id.asc() if sort_order == "asc" else Document.id.desc()
    rows = db.execute(
        statement.order_by(ordering.nulls_last(), tie_breaker)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    pages = (total + page_size - 1) // page_size
    return DocumentPage(
        items=[document_read_from_row(row) for row in rows],
        page=page,
        page_size=page_size,
        total=total,
        pages=pages,
    )


@router.get("/{document_id}", response_model=DocumentRead)
def get_document(
    document_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
) -> DocumentRead:
    row = get_document_row(db, access, document_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    return document_read_from_row(row)

