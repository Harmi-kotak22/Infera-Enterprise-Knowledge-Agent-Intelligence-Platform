from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.documents.models import Document, DocumentVersion
from app.modules.identity.models import Organization
from app.modules.rag.models import (
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    PREPROCESSING_VERSION,
    SUPPORTED_EMBEDDING_DIMENSIONS,
    SUPPORTED_EMBEDDING_MODEL,
    IndexingConfiguration,
    IndexingJob,
    IndexingRun,
)

ACTIVE_RUN_STATUSES = ("PENDING", "PROCESSING")
COMPATIBILITY_FIELDS = (
    "chunking_strategy",
    "chunk_size",
    "chunk_overlap",
    "embedding_model",
    "embedding_dimensions",
    "preprocessing_version",
    "model_revision",
    "tokenizer_revision",
    "max_sequence_tokens",
)


def configuration_snapshot(
    configuration: IndexingConfiguration,
    settings: Settings,
) -> dict[str, Any]:
    return {
        "configuration_id": str(configuration.id),
        "name": configuration.name,
        "description": configuration.description,
        "is_default": configuration.is_default,
        "created_by": str(configuration.created_by),
        "created_at": configuration.created_at.isoformat()
        if configuration.created_at
        else None,
        "updated_at": configuration.updated_at.isoformat()
        if configuration.updated_at
        else None,
        "chunking_strategy": configuration.chunking_strategy,
        "chunk_size": configuration.chunk_size,
        "chunk_overlap": configuration.chunk_overlap,
        "embedding_model": configuration.embedding_model,
        "embedding_dimensions": configuration.embedding_dimensions,
        "preprocessing_version": configuration.preprocessing_version,
        "model_revision": settings.INDEXING_MODEL_REVISION,
        "tokenizer_revision": settings.INDEXING_TOKENIZER_REVISION,
        "max_sequence_tokens": settings.INDEXING_MAX_SEQUENCE_TOKENS,
    }


def _snapshot_matches_configuration(
    snapshot: dict[str, Any],
    configuration: IndexingConfiguration,
    settings: Settings,
) -> bool:
    current = configuration_snapshot(configuration, settings)
    return all(snapshot.get(key) == current.get(key) for key in COMPATIBILITY_FIELDS)


def ensure_default_configuration(
    db: Session,
    organization_id: uuid.UUID,
    created_by: uuid.UUID,
) -> IndexingConfiguration:
    db.scalar(
        select(Organization)
        .where(Organization.id == organization_id)
        .with_for_update()
    )
    configuration = db.scalar(
        select(IndexingConfiguration)
        .where(
            IndexingConfiguration.organization_id == organization_id,
            IndexingConfiguration.is_default.is_(True),
        )
        .with_for_update()
    )
    if configuration is None:
        configuration = IndexingConfiguration(
            organization_id=organization_id,
            name="Default",
            chunking_strategy="FIXED_SIZE",
            chunk_size=DEFAULT_CHUNK_SIZE,
            chunk_overlap=DEFAULT_CHUNK_OVERLAP,
            embedding_model=SUPPORTED_EMBEDDING_MODEL,
            embedding_dimensions=SUPPORTED_EMBEDDING_DIMENSIONS,
            preprocessing_version=PREPROCESSING_VERSION,
            is_default=True,
            created_by=created_by,
        )
        db.add(configuration)
        db.flush()
    return configuration


def enqueue_version(
    db: Session,
    settings: Settings,
    organization_id: uuid.UUID,
    document_version_id: uuid.UUID,
    requested_by: uuid.UUID,
    *,
    configuration_id: uuid.UUID | None = None,
    commit: bool = True,
) -> tuple[IndexingRun, bool]:
    row = db.execute(
        select(DocumentVersion, Document)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            DocumentVersion.id == document_version_id,
            DocumentVersion.organization_id == organization_id,
            Document.organization_id == organization_id,
        )
        .with_for_update()
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document version not found",
        )
    version, document = row
    if document.lifecycle_status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only active documents can be indexed",
        )

    if configuration_id is None:
        configuration = ensure_default_configuration(
            db, organization_id, requested_by
        )
    else:
        configuration = db.scalar(
            select(IndexingConfiguration).where(
                IndexingConfiguration.id == configuration_id,
                IndexingConfiguration.organization_id == organization_id,
            )
        )
        if configuration is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Indexing configuration not found",
            )

    if configuration.is_default:
        sync_document_version_statuses(
            db,
            organization_id,
            configuration,
            settings,
            document_id=document.id,
        )

    existing = db.scalar(
        select(IndexingRun)
        .where(
            IndexingRun.organization_id == organization_id,
            IndexingRun.document_version_id == document_version_id,
            IndexingRun.configuration_id == configuration.id,
            IndexingRun.status.in_(ACTIVE_RUN_STATUSES),
        )
        .order_by(IndexingRun.created_at.desc(), IndexingRun.id.desc())
        .limit(1)
    )
    if existing is not None:
        if commit:
            db.commit()
        return existing, False

    snapshot = configuration_snapshot(configuration, settings)
    run = IndexingRun(
        organization_id=organization_id,
        document_version_id=version.id,
        configuration_id=configuration.id,
        configuration_snapshot=snapshot,
        status="PENDING",
        requested_by=requested_by,
        model_revision=settings.INDEXING_MODEL_REVISION,
        tokenizer_revision=settings.INDEXING_TOKENIZER_REVISION,
    )
    db.add(run)
    db.flush()
    job = IndexingJob(
        organization_id=organization_id,
        indexing_run_id=run.id,
        status="QUEUED",
        max_attempts=settings.INDEXING_MAX_ATTEMPTS,
        available_at=datetime.now(UTC),
    )
    db.add(job)
    db.flush()
    if commit:
        db.commit()
        db.refresh(run)
    return run, True


def enqueue_versions(
    db: Session,
    settings: Settings,
    organization_id: uuid.UUID,
    document_version_ids: list[uuid.UUID],
    requested_by: uuid.UUID,
    *,
    configuration_id: uuid.UUID | None = None,
) -> tuple[list[tuple[IndexingRun, bool]], list[uuid.UUID]]:
    enqueued = []
    for version_id in sorted(set(document_version_ids), key=str):
        run, created = enqueue_version(
            db,
            settings,
            organization_id,
            version_id,
            requested_by,
            configuration_id=configuration_id,
            commit=False,
        )
        enqueued.append((run, created))
    db.commit()
    for run, _ in enqueued:
        db.refresh(run)
    return enqueued, list(dict.fromkeys(document_version_ids))


def sync_document_version_statuses(
    db: Session,
    organization_id: uuid.UUID,
    configuration: IndexingConfiguration,
    settings: Settings,
    *,
    document_id: uuid.UUID | None = None,
) -> None:
    statement = (
        select(Document, DocumentVersion)
        .join(DocumentVersion, DocumentVersion.document_id == Document.id)
        .where(
            Document.organization_id == organization_id,
            Document.lifecycle_status != "DELETION_PENDING",
        )
    )
    if document_id is not None:
        statement = statement.where(Document.id == document_id)
    rows = db.execute(statement.with_for_update(of=DocumentVersion)).all()
    for document, version in rows:
        matching_runs = db.scalars(
            select(IndexingRun)
            .where(
                IndexingRun.document_version_id == version.id,
                IndexingRun.configuration_id == configuration.id,
                IndexingRun.status.in_(("READY", "PROCESSING", "PENDING", "FAILED")),
            )
            .order_by(IndexingRun.created_at.desc(), IndexingRun.id.desc())
        )
        compatible_runs = [
            run
            for run in matching_runs
            if _snapshot_matches_configuration(
                run.configuration_snapshot, configuration, settings
            )
        ]
        successful = next(
            (run for run in compatible_runs if run.status == "READY"),
            None,
        )
        active = next(
            (
                run
                for run in compatible_runs
                if run.status in {"PROCESSING", "PENDING"}
            ),
            None,
        )
        failed = next(
            (run for run in compatible_runs if run.status == "FAILED"),
            None,
        )
        if successful:
            version.processing_status = "READY"
            version.processing_error = None
        elif active:
            version.processing_status = (
                "PROCESSING" if active.status == "PROCESSING" else "PENDING"
            )
        elif failed:
            version.processing_status = "FAILED"
            version.processing_error = failed.error_message
        else:
            version.processing_status = "PENDING"
            version.processing_error = None
            version.processed_at = None


def reconcile_default_statuses(db: Session, settings: Settings) -> None:
    configurations = db.scalars(
        select(IndexingConfiguration).where(
            IndexingConfiguration.is_default.is_(True)
        )
    ).all()
    for configuration in configurations:
        sync_document_version_statuses(
            db, configuration.organization_id, configuration, settings
        )
    db.commit()


def cancel_document_jobs(db: Session, document_id: uuid.UUID) -> None:
    from app.modules.documents.models import DocumentVersion

    rows = db.execute(
        select(IndexingJob, IndexingRun, DocumentVersion)
        .join(IndexingRun, IndexingRun.id == IndexingJob.indexing_run_id)
        .join(DocumentVersion, DocumentVersion.id == IndexingRun.document_version_id)
        .where(
            DocumentVersion.document_id == document_id,
            IndexingJob.status.in_(("QUEUED", "RUNNING")),
        )
        .with_for_update(of=(IndexingJob, IndexingRun, DocumentVersion))
    ).all()
    now = datetime.now(UTC)
    for job, run, version in rows:
        job.status = "CANCELLED"
        job.locked_by = None
        job.locked_at = None
        job.heartbeat_at = None
        job.last_error = None
        job.updated_at = now
        run.status = "CANCELLED"
        run.current_stage = None
        run.completed_at = now
        if version.processing_status == "PROCESSING":
            version.processing_status = "PENDING"
