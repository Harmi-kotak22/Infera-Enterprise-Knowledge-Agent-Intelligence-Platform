import uuid

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.modules.documents.models import DocumentVersion
from app.modules.rag.models import (
    Chunk,
    ChunkEmbedding,
    DocumentPage,
    IndexingJob,
    IndexingRun,
)


def run_page(
    db: Session,
    organization_id: uuid.UUID,
    *,
    offset: int,
    limit: int,
    run_status: str | None = None,
    document_version_id: uuid.UUID | None = None,
):
    statement = select(IndexingRun).where(
        IndexingRun.organization_id == organization_id
    )
    if run_status:
        statement = statement.where(IndexingRun.status == run_status)
    if document_version_id:
        statement = statement.where(
            IndexingRun.document_version_id == document_version_id
        )
    total = int(
        db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    )
    rows = db.scalars(
        statement.order_by(IndexingRun.created_at.desc(), IndexingRun.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return rows, total


def get_run(
    db: Session, organization_id: uuid.UUID, run_id: uuid.UUID
) -> IndexingRun | None:
    return db.scalar(
        select(IndexingRun).where(
            IndexingRun.id == run_id,
            IndexingRun.organization_id == organization_id,
        )
    )


def get_job_for_run(
    db: Session, organization_id: uuid.UUID, run_id: uuid.UUID
) -> IndexingJob | None:
    return db.scalar(
        select(IndexingJob).where(
            IndexingJob.indexing_run_id == run_id,
            IndexingJob.organization_id == organization_id,
        )
    )


def page_counts(db: Session, organization_id: uuid.UUID) -> dict[str, int]:
    run_counts = {
        row[0]: int(row[1])
        for row in db.execute(
            select(IndexingRun.status, func.count())
            .where(IndexingRun.organization_id == organization_id)
            .group_by(IndexingRun.status)
        )
    }
    job_counts = {
        row[0]: int(row[1])
        for row in db.execute(
            select(IndexingJob.status, func.count())
            .where(IndexingJob.organization_id == organization_id)
            .group_by(IndexingJob.status)
        )
    }
    version_counts = {
        row[0]: int(row[1])
        for row in db.execute(
            select(DocumentVersion.processing_status, func.count())
            .where(DocumentVersion.organization_id == organization_id)
            .group_by(DocumentVersion.processing_status)
        )
    }
    return {
        "run_counts": run_counts,
        "job_counts": job_counts,
        "pending_versions": version_counts.get("PENDING", 0),
        "processing_versions": version_counts.get("PROCESSING", 0),
        "ready_versions": version_counts.get("READY", 0),
        "failed_versions": version_counts.get("FAILED", 0),
    }


def pages_for_run(
    db: Session,
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    offset: int,
    limit: int,
):
    statement = select(DocumentPage).where(
        DocumentPage.organization_id == organization_id,
        DocumentPage.indexing_run_id == run_id,
    )
    total = int(
        db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    )
    items = db.scalars(
        statement.order_by(DocumentPage.page_number, DocumentPage.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return items, total


def chunks_for_run(
    db: Session,
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    offset: int,
    limit: int,
):
    statement = select(
        Chunk,
        exists(
            select(ChunkEmbedding.id).where(
                ChunkEmbedding.chunk_id == Chunk.id,
                ChunkEmbedding.organization_id == organization_id,
            )
        ).label("embedding_available"),
    ).where(
        Chunk.organization_id == organization_id,
        Chunk.indexing_run_id == run_id,
    )
    total = int(
        db.scalar(
            select(func.count()).select_from(
                select(Chunk.id).where(
                    Chunk.organization_id == organization_id,
                    Chunk.indexing_run_id == run_id,
                ).subquery()
            )
        )
        or 0
    )
    rows = db.execute(
        statement.order_by(Chunk.chunk_index, Chunk.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return rows, total


def get_chunk(
    db: Session,
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
    chunk_id: uuid.UUID,
):
    statement = select(
        Chunk,
        exists(
            select(ChunkEmbedding.id).where(
                ChunkEmbedding.chunk_id == Chunk.id,
                ChunkEmbedding.organization_id == organization_id,
            )
        ).label("embedding_available"),
    ).where(
        Chunk.id == chunk_id,
        Chunk.organization_id == organization_id,
        Chunk.indexing_run_id == run_id,
    )
    return db.execute(statement).first()
