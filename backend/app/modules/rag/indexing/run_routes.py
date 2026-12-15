import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status

from app.core.config import Settings, get_settings
from app.modules.identity.dependencies import AdminMembership, DatabaseSession
from app.modules.rag.indexing import run_repositories, run_services
from app.modules.rag.indexing.run_schemas import (
    IndexedChunkPage,
    IndexedChunkRead,
    IndexedPagePage,
    IndexedPageRead,
    IndexingBatchCreate,
    IndexingJobRead,
    IndexingRunBatchRead,
    IndexingRunCreate,
    IndexingRunDetail,
    IndexingRunPage,
    IndexingRunRead,
    IndexingSummaryRead,
)

router = APIRouter(
    prefix="/organizations/{organization_id}/indexing-runs",
    tags=["Document indexing"],
)


def _detail(run, job) -> IndexingRunDetail:
    return IndexingRunDetail(
        **IndexingRunRead.model_validate(run).model_dump(),
        job=IndexingJobRead.model_validate(job),
    )


@router.post(
    "",
    response_model=IndexingRunDetail,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_indexing(
    organization_id: uuid.UUID,
    request: IndexingRunCreate,
    membership: AdminMembership,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> IndexingRunDetail:
    run, _ = run_services.create_run(
        db,
        settings,
        organization_id,
        membership.profile_id,
        request.document_version_id,
        request.configuration_id,
    )
    return _detail(*run_services.get_run_detail(db, organization_id, run.id))


@router.post(
    "/batch",
    response_model=IndexingRunBatchRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_indexing_batch(
    organization_id: uuid.UUID,
    request: IndexingBatchCreate,
    membership: AdminMembership,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> IndexingRunBatchRead:
    results, _ = run_services.create_batch(
        db,
        settings,
        organization_id,
        membership.profile_id,
        request.document_version_ids,
        request.configuration_id,
    )
    return IndexingRunBatchRead(
        runs=[
            _detail(
                *run_services.get_run_detail(db, organization_id, run.id)
            )
            for run, _ in results
        ],
        reused=[run.id for run, created in results if not created],
    )


@router.get("/summary", response_model=IndexingSummaryRead)
def indexing_summary(
    organization_id: uuid.UUID,
    _: AdminMembership,
    db: DatabaseSession,
) -> IndexingSummaryRead:
    return IndexingSummaryRead(
        **run_repositories.page_counts(db, organization_id)
    )


@router.get("", response_model=IndexingRunPage)
def list_indexing_runs(
    organization_id: uuid.UUID,
    _: AdminMembership,
    db: DatabaseSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    run_status: Annotated[
        Literal["PENDING", "PROCESSING", "READY", "FAILED", "CANCELLED"] | None,
        Query(alias="status"),
    ] = None,
    document_version_id: uuid.UUID | None = None,
) -> IndexingRunPage:
    items, total = run_services.list_runs(
        db,
        organization_id,
        page=page,
        page_size=page_size,
        run_status=run_status,
        document_version_id=document_version_id,
    )
    return IndexingRunPage(
        items=items,
        page=page,
        page_size=page_size,
        total=total,
        pages=(total + page_size - 1) // page_size,
    )


@router.get("/{run_id}", response_model=IndexingRunDetail)
def get_indexing_run(
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
    _: AdminMembership,
    db: DatabaseSession,
) -> IndexingRunDetail:
    return _detail(*run_services.get_run_detail(db, organization_id, run_id))


@router.post("/{run_id}/retry", response_model=IndexingRunDetail)
def retry_indexing_run(
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
    _: AdminMembership,
    db: DatabaseSession,
) -> IndexingRunDetail:
    run, job = run_services.retry_run(db, organization_id, run_id)
    return _detail(run, job)


@router.post("/{run_id}/cancel", response_model=IndexingRunDetail)
def cancel_indexing_run(
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
    _: AdminMembership,
    db: DatabaseSession,
) -> IndexingRunDetail:
    run, job = run_services.cancel_queued_run(db, organization_id, run_id)
    return _detail(run, job)


@router.get("/{run_id}/pages", response_model=IndexedPagePage)
def list_indexed_pages(
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
    _: AdminMembership,
    db: DatabaseSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> IndexedPagePage:
    items, total = run_services.list_pages(
        db, organization_id, run_id, page=page, page_size=page_size
    )
    return IndexedPagePage(
        items=[IndexedPageRead.model_validate(item) for item in items],
        page=page,
        page_size=page_size,
        total=total,
        pages=(total + page_size - 1) // page_size,
    )


@router.get("/{run_id}/chunks", response_model=IndexedChunkPage)
def list_indexed_chunks(
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
    _: AdminMembership,
    db: DatabaseSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> IndexedChunkPage:
    rows, total = run_services.list_chunks(
        db, organization_id, run_id, page=page, page_size=page_size
    )
    return IndexedChunkPage(
        items=[
            IndexedChunkRead(
                id=chunk.id,
                document_version_id=chunk.document_version_id,
                indexing_run_id=chunk.indexing_run_id,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                content_hash=chunk.content_hash,
                token_count=chunk.token_count,
                character_count=chunk.character_count,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                source_spans=chunk.source_spans,
                metadata=chunk.metadata_json,
                embedding_available=embedding_available,
                created_at=chunk.created_at,
            )
            for chunk, embedding_available in rows
        ],
        page=page,
        page_size=page_size,
        total=total,
        pages=(total + page_size - 1) // page_size,
    )


@router.get("/{run_id}/chunks/{chunk_id}", response_model=IndexedChunkRead)
def get_indexed_chunk(
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
    chunk_id: uuid.UUID,
    _: AdminMembership,
    db: DatabaseSession,
) -> IndexedChunkRead:
    chunk, embedding_available = run_services.get_chunk(
        db, organization_id, run_id, chunk_id
    )
    return IndexedChunkRead(
        id=chunk.id,
        document_version_id=chunk.document_version_id,
        indexing_run_id=chunk.indexing_run_id,
        chunk_index=chunk.chunk_index,
        content=chunk.content,
        content_hash=chunk.content_hash,
        token_count=chunk.token_count,
        character_count=chunk.character_count,
        page_start=chunk.page_start,
        page_end=chunk.page_end,
        source_spans=chunk.source_spans,
        metadata=chunk.metadata_json,
        embedding_available=embedding_available,
        created_at=chunk.created_at,
    )
