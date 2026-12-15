import json
import tempfile
import uuid
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from pydantic import ValidationError
from starlette.responses import StreamingResponse

from app.core.config import Settings, get_settings
from app.modules.documents.authorization import DocumentAccessContext
from app.modules.documents.models import Document, DocumentVersion
from app.modules.documents.operations import (
    archive_document,
    delete_archived_document,
    get_document_activity,
    get_document_permissions,
    get_document_version,
    list_document_versions,
    list_pending_deletions,
    restore_document,
    update_document_metadata,
    update_document_permissions,
    upload_document_version,
)
from app.modules.documents.repositories import (
    count_document_rows,
    document_rows_statement,
    get_document_row,
    get_version_row,
    summary_for_access,
)
from app.modules.documents.schemas import (
    BatchDocumentUploadResult,
    DocumentActivityPage,
    DocumentDeletionConfirmation,
    DocumentDeletionPendingPage,
    DocumentLifecycleRead,
    DocumentMetadataUpdate,
    DocumentPage,
    DocumentPermissionsRead,
    DocumentPermissionUpdate,
    DocumentRead,
    DocumentSummary,
    DocumentUploadFailure,
    DocumentUploadMetadata,
    DocumentUploadSuccess,
    DocumentVersionPage,
    DocumentVersionRead,
)
from app.modules.documents.services import (
    document_read_from_row,
    sanitize_filename,
    upload_document,
)
from app.modules.documents.storage import (
    DocumentObjectNotFound,
    DocumentObjectStream,
    DocumentRangeNotSatisfiable,
    DocumentStorageError,
    SupabaseDocumentStorage,
)
from app.modules.identity.dependencies import AdminMembership, DatabaseSession

router = APIRouter(
    prefix="/organizations/{organization_id}/documents",
    tags=["Organization documents"],
)

PDF_STREAM_RESPONSES = {
    200: {
        "content": {
            "application/pdf": {
                "schema": {"type": "string", "format": "binary"}
            }
        }
    },
    206: {
        "description": "Partial PDF content returned for a byte-range request",
        "content": {
            "application/pdf": {
                "schema": {"type": "string", "format": "binary"}
            }
        },
    },
    404: {"description": "Document version or stored file not found"},
    416: {"description": "Requested byte range is not satisfiable"},
    502: {"description": "Private document storage failed"},
    503: {"description": "Private document storage is not configured"},
}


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


async def _stream_body(stream: DocumentObjectStream):
    try:
        async for chunk in stream.response.aiter_raw():
            yield chunk
    finally:
        await stream.close()


def _content_disposition(disposition: str, filename: str) -> str:
    fallback = "".join(
        character if 32 <= ord(character) < 127 else "_"
        for character in filename
    ).replace('"', "'").replace("\\", "_")
    fallback = fallback.strip() or "document.pdf"
    encoded = quote(filename, safe="")
    return (
        f'{disposition}; filename="{fallback}"; '
        f"filename*=UTF-8''{encoded}"
    )


async def _document_pdf_response(
    document_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
    settings: Settings,
    *,
    version_id: uuid.UUID | None,
    range_header: str | None,
    disposition: str,
) -> StreamingResponse:
    row = get_version_row(db, access, document_id, version_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document version not found",
        )
    _, version, _ = row
    try:
        storage = SupabaseDocumentStorage(settings)
    except DocumentStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Private document storage is not configured",
        ) from exc
    try:
        stream = await storage.open_download(version.storage_path, range_header)
    except DocumentObjectNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored document file was not found",
        ) from exc
    except DocumentRangeNotSatisfiable as exc:
        headers = {}
        if exc.content_range:
            headers["Content-Range"] = exc.content_range
        raise HTTPException(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            detail="The requested byte range is not satisfiable",
            headers=headers,
        ) from exc
    except DocumentStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Private document storage is unavailable",
        ) from exc

    headers = {
        "Content-Type": "application/pdf",
        "Content-Disposition": _content_disposition(
            disposition, sanitize_filename(version.original_filename)
        ),
        "Cache-Control": "private, no-store, max-age=0",
        "Pragma": "no-cache",
        "X-Content-Type-Options": "nosniff",
        "Accept-Ranges": "bytes",
    }
    for header_name in ("Content-Length", "Content-Range"):
        value = stream.response.headers.get(header_name)
        if value:
            headers[header_name] = value
    return StreamingResponse(
        _stream_body(stream),
        status_code=stream.response.status_code,
        headers=headers,
        media_type="application/pdf",
    )

@router.get("/summary", response_model=DocumentSummary)
def document_summary(
    access: DocumentAccessContext,
    db: DatabaseSession,
) -> DocumentSummary:
    return DocumentSummary(**summary_for_access(db, access))


@router.patch("/{document_id}", response_model=DocumentRead)
def edit_document_metadata(
    document_id: uuid.UUID,
    request: DocumentMetadataUpdate,
    access: DocumentAccessContext,
    db: DatabaseSession,
    _: AdminMembership,
) -> DocumentRead:
    return update_document_metadata(db, access, document_id, request)


@router.get(
    "/{document_id}/versions",
    response_model=DocumentVersionPage,
)
def document_versions(
    document_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> DocumentVersionPage:
    return list_document_versions(
        db, access, document_id, page=page, page_size=page_size
    )


@router.get(
    "/{document_id}/versions/{version_id}",
    response_model=DocumentVersionRead,
)
def document_version(
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
) -> DocumentVersionRead:
    return get_document_version(db, access, document_id, version_id)


@router.post(
    "/{document_id}/versions",
    response_model=DocumentVersionRead,
    status_code=status.HTTP_201_CREATED,
)
async def replace_document_version(
    document_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
    _: AdminMembership,
    file: Annotated[UploadFile, File()],
    change_notes: Annotated[str | None, Form(max_length=2000)] = None,
) -> DocumentVersionRead:
    try:
        with tempfile.TemporaryDirectory(
            prefix="infera-document-version-"
        ) as directory:
            staged = await _stage_files([file], Path(directory), settings)
            return await upload_document_version(
                db,
                settings,
                access,
                document_id,
                staged[0][0],
                file.filename,
                file.content_type,
                change_notes,
            )
    finally:
        await file.close()


@router.get(
    "/{document_id}/preview",
    response_class=StreamingResponse,
    responses=PDF_STREAM_RESPONSES,
)
async def preview_current_document(
    document_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
    range_header: Annotated[str | None, Header(alias="Range")] = None,
) -> StreamingResponse:
    return await _document_pdf_response(
        document_id,
        access,
        db,
        settings,
        version_id=None,
        range_header=range_header,
        disposition="inline",
    )


@router.get(
    "/{document_id}/versions/{version_id}/preview",
    response_class=StreamingResponse,
    responses=PDF_STREAM_RESPONSES,
)
async def preview_document_version(
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
    range_header: Annotated[str | None, Header(alias="Range")] = None,
) -> StreamingResponse:
    return await _document_pdf_response(
        document_id,
        access,
        db,
        settings,
        version_id=version_id,
        range_header=range_header,
        disposition="inline",
    )


@router.get(
    "/{document_id}/download",
    response_class=StreamingResponse,
    responses=PDF_STREAM_RESPONSES,
)
async def download_current_document(
    document_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
    range_header: Annotated[str | None, Header(alias="Range")] = None,
) -> StreamingResponse:
    return await _document_pdf_response(
        document_id,
        access,
        db,
        settings,
        version_id=None,
        range_header=range_header,
        disposition="attachment",
    )


@router.get(
    "/{document_id}/versions/{version_id}/download",
    response_class=StreamingResponse,
    responses=PDF_STREAM_RESPONSES,
)
async def download_document_version(
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
    range_header: Annotated[str | None, Header(alias="Range")] = None,
) -> StreamingResponse:
    return await _document_pdf_response(
        document_id,
        access,
        db,
        settings,
        version_id=version_id,
        range_header=range_header,
        disposition="attachment",
    )


@router.get(
    "/{document_id}/permissions",
    response_model=DocumentPermissionsRead,
)
def document_permissions(
    document_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
    _: AdminMembership,
) -> DocumentPermissionsRead:
    return get_document_permissions(db, access, document_id)


@router.patch(
    "/{document_id}/permissions",
    response_model=DocumentPermissionsRead,
)
def edit_document_permissions(
    document_id: uuid.UUID,
    request: DocumentPermissionUpdate,
    access: DocumentAccessContext,
    db: DatabaseSession,
    _: AdminMembership,
) -> DocumentPermissionsRead:
    return update_document_permissions(db, access, document_id, request)


@router.post(
    "/{document_id}/archive",
    response_model=DocumentLifecycleRead,
)
def archive(
    document_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
    _: AdminMembership,
) -> DocumentLifecycleRead:
    return archive_document(db, access, document_id)


@router.post(
    "/{document_id}/restore",
    response_model=DocumentLifecycleRead,
)
def restore(
    document_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
    _: AdminMembership,
) -> DocumentLifecycleRead:
    return restore_document(db, access, document_id, settings)


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def permanently_delete_document(
    document_id: uuid.UUID,
    request: DocumentDeletionConfirmation,
    access: DocumentAccessContext,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
    _: AdminMembership,
) -> Response:
    await delete_archived_document(
        db,
        settings,
        access,
        document_id,
        confirmation=request.confirmation,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{document_id}/retry-deletion",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def retry_document_deletion(
    document_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
    _: AdminMembership,
) -> Response:
    await delete_archived_document(
        db,
        settings,
        access,
        document_id,
        confirmation=None,
        retry=True,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/deletion-pending",
    response_model=DocumentDeletionPendingPage,
)
def pending_document_deletions(
    access: DocumentAccessContext,
    db: DatabaseSession,
    _: AdminMembership,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> DocumentDeletionPendingPage:
    items, total = list_pending_deletions(
        db, access, page=page, page_size=page_size
    )
    return DocumentDeletionPendingPage(
        items=items,
        page=page,
        page_size=page_size,
        total=total,
        pages=(total + page_size - 1) // page_size,
    )


@router.get(
    "/{document_id}/activities",
    response_model=DocumentActivityPage,
)
def document_activities(
    document_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
    _: AdminMembership,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> DocumentActivityPage:
    return get_document_activity(
        db, access, document_id, page=page, page_size=page_size
    )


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

