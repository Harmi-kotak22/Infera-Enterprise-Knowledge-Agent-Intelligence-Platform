import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.documents.models import Document, DocumentVersion
from app.modules.rag.indexing import run_repositories
from app.modules.rag.indexing.jobs import enqueue_version, enqueue_versions
from app.modules.rag.models import (
    Chunk,
    DocumentPage,
    IndexingJob,
    IndexingRun,
)


def create_run(
    db: Session,
    settings: Settings,
    organization_id: uuid.UUID,
    requested_by: uuid.UUID,
    document_version_id: uuid.UUID,
    configuration_id: uuid.UUID | None,
) -> tuple[IndexingRun, bool]:
    try:
        return enqueue_version(
            db,
            settings,
            organization_id,
            document_version_id,
            requested_by,
            configuration_id=configuration_id,
        )
    except Exception:
        db.rollback()
        raise


def create_batch(
    db: Session,
    settings: Settings,
    organization_id: uuid.UUID,
    requested_by: uuid.UUID,
    version_ids: list[uuid.UUID],
    configuration_id: uuid.UUID | None,
) -> tuple[list[tuple[IndexingRun, bool]], list[uuid.UUID]]:
    try:
        return enqueue_versions(
            db,
            settings,
            organization_id,
            version_ids,
            requested_by,
            configuration_id=configuration_id,
        )
    except Exception:
        db.rollback()
        raise


def list_runs(
    db: Session,
    organization_id: uuid.UUID,
    *,
    page: int,
    page_size: int,
    run_status: str | None,
    document_version_id: uuid.UUID | None,
):
    rows, total = run_repositories.run_page(
        db,
        organization_id,
        offset=(page - 1) * page_size,
        limit=page_size,
        run_status=run_status,
        document_version_id=document_version_id,
    )
    return rows, total


def get_run_detail(
    db: Session,
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
) -> tuple[IndexingRun, IndexingJob]:
    run = run_repositories.get_run(db, organization_id, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Indexing run not found")
    job = run_repositories.get_job_for_run(db, organization_id, run_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Indexing job not found")
    return run, job


def retry_run(
    db: Session,
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
) -> tuple[IndexingRun, IndexingJob]:
    source = db.execute(
        select(Document.id, DocumentVersion.id)
        .join(DocumentVersion, DocumentVersion.document_id == Document.id)
        .join(IndexingRun, IndexingRun.document_version_id == DocumentVersion.id)
        .where(
            IndexingRun.id == run_id,
            IndexingRun.organization_id == organization_id,
            DocumentVersion.organization_id == organization_id,
            Document.organization_id == organization_id,
        )
    ).first()
    if source is None:
        raise HTTPException(status_code=404, detail="Indexing run not found")
    document = db.scalar(
        select(Document)
        .where(
            Document.id == source[0],
            Document.organization_id == organization_id,
        )
        .with_for_update()
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Indexing run not found")
    if document.lifecycle_status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only active documents can be indexed",
        )
    job = db.scalar(
        select(IndexingJob)
        .where(
            IndexingJob.indexing_run_id == run_id,
            IndexingJob.organization_id == organization_id,
        )
        .with_for_update()
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Indexing job not found")
    run = db.scalar(
        select(IndexingRun)
        .where(
            IndexingRun.id == run_id,
            IndexingRun.organization_id == organization_id,
        )
        .with_for_update()
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Indexing run not found")
    if run.status != "FAILED" or job.status != "FAILED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only failed indexing runs can be retried",
        )
    if job.attempt_count >= job.max_attempts:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The run reached its maximum attempts; create a new indexing run",
        )
    db.execute(delete(DocumentPage).where(DocumentPage.indexing_run_id == run_id))
    db.execute(delete(Chunk).where(Chunk.indexing_run_id == run_id))
    run.status = "PENDING"
    run.current_stage = None
    run.total_pages = 0
    run.extracted_pages = 0
    run.total_chunks = 0
    run.total_tokens = 0
    run.total_embeddings = 0
    run.download_duration_ms = None
    run.extraction_duration_ms = None
    run.preprocessing_duration_ms = None
    run.chunking_duration_ms = None
    run.embedding_duration_ms = None
    run.total_duration_ms = None
    run.error_code = None
    run.error_message = None
    run.completed_at = None
    job.status = "QUEUED"
    job.available_at = datetime.now(UTC)
    job.locked_by = None
    job.locked_at = None
    job.heartbeat_at = None
    job.last_error = None
    db.commit()
    db.refresh(run)
    db.refresh(job)
    return run, job


def cancel_queued_run(
    db: Session,
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
) -> tuple[IndexingRun, IndexingJob]:
    document_id = db.scalar(
        select(Document.id)
        .join(DocumentVersion, DocumentVersion.document_id == Document.id)
        .join(IndexingRun, IndexingRun.document_version_id == DocumentVersion.id)
        .where(
            IndexingRun.id == run_id,
            IndexingRun.organization_id == organization_id,
            Document.organization_id == organization_id,
        )
    )
    if document_id is None:
        raise HTTPException(status_code=404, detail="Indexing run not found")
    document = db.scalar(
        select(Document)
        .where(
            Document.id == document_id,
            Document.organization_id == organization_id,
        )
        .with_for_update()
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Indexing run not found")
    job = db.scalar(
        select(IndexingJob)
        .where(
            IndexingJob.indexing_run_id == run_id,
            IndexingJob.organization_id == organization_id,
        )
        .with_for_update()
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Indexing job not found")
    run = db.scalar(
        select(IndexingRun)
        .where(
            IndexingRun.id == run_id,
            IndexingRun.organization_id == organization_id,
        )
        .with_for_update()
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Indexing run not found")
    if job.status != "QUEUED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only queued indexing jobs can be cancelled",
        )
    job.status = "CANCELLED"
    job.last_error = None
    run.status = "CANCELLED"
    run.current_stage = None
    run.completed_at = datetime.now(UTC)
    db.commit()
    db.refresh(run)
    db.refresh(job)
    return run, job


def list_pages(
    db: Session,
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    page: int,
    page_size: int,
):
    _require_run(db, organization_id, run_id)
    return run_repositories.pages_for_run(
        db,
        organization_id,
        run_id,
        offset=(page - 1) * page_size,
        limit=page_size,
    )


def list_chunks(
    db: Session,
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    page: int,
    page_size: int,
):
    _require_run(db, organization_id, run_id)
    return run_repositories.chunks_for_run(
        db,
        organization_id,
        run_id,
        offset=(page - 1) * page_size,
        limit=page_size,
    )


def get_chunk(
    db: Session,
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
    chunk_id: uuid.UUID,
):
    _require_run(db, organization_id, run_id)
    row = run_repositories.get_chunk(db, organization_id, run_id, chunk_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Chunk not found")
    return row


def _require_run(db: Session, organization_id: uuid.UUID, run_id: uuid.UUID):
    if run_repositories.get_run(db, organization_id, run_id) is None:
        raise HTTPException(status_code=404, detail="Indexing run not found")
