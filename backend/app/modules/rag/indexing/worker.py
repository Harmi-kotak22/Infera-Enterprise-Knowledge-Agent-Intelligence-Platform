from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import socket
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.modules.documents.models import Document, DocumentVersion
from app.modules.documents.storage import (
    DocumentStorageError,
    SupabaseDocumentStorage,
)
from app.modules.rag.indexing.embeddings import EmbeddingError, generate_embeddings
from app.modules.rag.indexing.jobs import (
    _snapshot_matches_configuration,
    reconcile_default_statuses,
)
from app.modules.rag.indexing.pipeline import (
    IndexingPipelineError,
    run_indexing_pipeline,
)
from app.modules.rag.indexing.tokenization import load_tokenizer_bundle
from app.modules.rag.models import (
    Chunk,
    ChunkEmbedding,
    DocumentPage,
    IndexingConfiguration,
    IndexingJob,
    IndexingRun,
)
from db.session import SessionLocal

logger = logging.getLogger("infera.indexing")


class LeaseLost(Exception):
    pass


@dataclass(frozen=True)
class ClaimedJob:
    job_id: uuid.UUID
    run_id: uuid.UUID
    organization_id: uuid.UUID
    document_version_id: uuid.UUID
    attempt_count: int
    claim_token: str


def _delete_partial_results(db: Session, run_id: uuid.UUID) -> None:
    db.execute(delete(DocumentPage).where(DocumentPage.indexing_run_id == run_id))
    db.execute(delete(Chunk).where(Chunk.indexing_run_id == run_id))


def _backoff_seconds(attempt: int) -> int:
    return min(300, 15 * (2 ** max(0, attempt - 1)))


def _default_configuration_for_run(
    db: Session,
    run: IndexingRun,
    settings: Settings,
) -> IndexingConfiguration | None:
    configuration = db.scalar(
        select(IndexingConfiguration).where(
            IndexingConfiguration.organization_id == run.organization_id,
            IndexingConfiguration.is_default.is_(True),
        )
    )
    if (
        configuration is None
        or configuration.id != run.configuration_id
        or not _snapshot_matches_configuration(
            run.configuration_snapshot, configuration, settings
        )
    ):
        return None
    return configuration


def _has_compatible_ready_run(
    db: Session,
    version_id: uuid.UUID,
    configuration: IndexingConfiguration,
    settings: Settings,
) -> bool:
    successful = db.scalars(
        select(IndexingRun).where(
            IndexingRun.document_version_id == version_id,
            IndexingRun.configuration_id == configuration.id,
            IndexingRun.status == "READY",
        )
    ).all()
    return any(
        _snapshot_matches_configuration(
            run.configuration_snapshot, configuration, settings
        )
        for run in successful
    )


def _recover_abandoned_jobs(db: Session, settings: Settings, now: datetime) -> None:
    cutoff = now - timedelta(seconds=settings.INDEXING_LEASE_TIMEOUT_SECONDS)
    stale_jobs = db.scalars(
        select(IndexingJob)
        .where(
            IndexingJob.status == "RUNNING",
            (
                (IndexingJob.heartbeat_at < cutoff)
                | (
                    IndexingJob.heartbeat_at.is_(None)
                    & (IndexingJob.locked_at < cutoff)
                )
            ),
        )
        .order_by(IndexingJob.id)
        .limit(100)
        .with_for_update(skip_locked=True)
    ).all()
    for job in stale_jobs:
        run = db.scalar(
            select(IndexingRun)
            .where(IndexingRun.id == job.indexing_run_id)
            .with_for_update()
        )
        if run is None:
            job.status = "FAILED"
            job.locked_by = None
            job.locked_at = None
            job.heartbeat_at = None
            job.last_error = "The indexing run no longer exists."
            continue
        _delete_partial_results(db, run.id)
        error = "Worker lease expired before the indexing attempt completed."
        run.error_code = "WORKER_LEASE_EXPIRED"
        run.error_message = error
        run.current_stage = None
        if job.attempt_count < job.max_attempts:
            job.status = "QUEUED"
            job.available_at = now + timedelta(
                seconds=_backoff_seconds(job.attempt_count)
            )
            run.status = "PENDING"
        else:
            job.status = "FAILED"
            run.status = "FAILED"
            run.completed_at = now
        job.last_error = error
        job.locked_by = None
        job.locked_at = None
        job.heartbeat_at = None
        job.updated_at = now
        version = db.scalar(
            select(DocumentVersion)
            .where(DocumentVersion.id == run.document_version_id)
            .with_for_update()
        )
        configuration = _default_configuration_for_run(db, run, settings)
        if (
            version is not None
            and configuration is not None
            and not _has_compatible_ready_run(
                db, version.id, configuration, settings
            )
        ):
            version.processing_status = (
                "PENDING" if job.status == "QUEUED" else "FAILED"
            )


def claim_next_job(
    db: Session,
    settings: Settings,
    worker_identity: str,
) -> ClaimedJob | None:
    now = datetime.now(UTC)
    _recover_abandoned_jobs(db, settings, now)
    candidates = db.execute(
        select(IndexingJob.id, Document.id)
        .join(IndexingRun, IndexingRun.id == IndexingJob.indexing_run_id)
        .join(DocumentVersion, DocumentVersion.id == IndexingRun.document_version_id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            IndexingJob.status == "QUEUED",
            IndexingJob.available_at <= now,
        )
        .order_by(IndexingJob.available_at, IndexingJob.created_at, IndexingJob.id)
        .limit(100)
    ).all()
    for job_id, document_id in candidates:
        document = db.scalar(
            select(Document)
            .where(Document.id == document_id)
            .with_for_update(skip_locked=True)
        )
        if document is None:
            db.commit()
            continue
        job = db.scalar(
            select(IndexingJob)
            .where(
                IndexingJob.id == job_id,
                IndexingJob.status == "QUEUED",
                IndexingJob.available_at <= now,
            )
            .with_for_update(skip_locked=True)
        )
        if job is None:
            db.commit()
            continue
        run = db.scalar(
            select(IndexingRun)
            .where(IndexingRun.id == job.indexing_run_id)
            .with_for_update()
        )
        if run is None or run.status in {"CANCELLED", "READY"}:
            job.status = "CANCELLED"
            job.locked_by = None
            db.commit()
            continue
        version = db.scalar(
            select(DocumentVersion)
            .where(
                DocumentVersion.id == run.document_version_id,
                DocumentVersion.organization_id == run.organization_id,
            )
            .with_for_update()
        )
        if version is None or document.lifecycle_status != "ACTIVE":
            job.status = "CANCELLED"
            job.locked_by = None
            run.status = "CANCELLED"
            run.completed_at = now
            run.current_stage = None
            db.commit()
            continue

        _delete_partial_results(db, run.id)
        job.attempt_count += 1
        job.status = "RUNNING"
        job.locked_by = f"{worker_identity[:100]}:{uuid.uuid4()}"
        job.locked_at = now
        job.heartbeat_at = now
        job.last_error = None
        job.updated_at = now
        run.status = "PROCESSING"
        run.current_stage = "VALIDATING"
        run.started_at = run.started_at or now
        run.completed_at = None
        run.error_code = None
        run.error_message = None
        run.total_pages = 0
        run.extracted_pages = 0
        run.total_chunks = 0
        run.total_tokens = 0
        run.total_embeddings = 0
        configuration = _default_configuration_for_run(db, run, settings)
        if (
            configuration is not None
            and not _has_compatible_ready_run(db, version.id, configuration, settings)
        ):
            version.processing_status = "PROCESSING"
            version.processing_error = None
        claim = ClaimedJob(
            job_id=job.id,
            run_id=run.id,
            organization_id=run.organization_id,
            document_version_id=run.document_version_id,
            attempt_count=job.attempt_count,
            claim_token=job.locked_by,
        )
        db.commit()
        return claim
    db.commit()
    return None


def heartbeat(claim: ClaimedJob) -> bool:
    now = datetime.now(UTC)
    with SessionLocal() as db:
        result = db.execute(
            update(IndexingJob)
            .where(
                IndexingJob.id == claim.job_id,
                IndexingJob.status == "RUNNING",
                IndexingJob.locked_by == claim.claim_token,
            )
            .values(heartbeat_at=now, updated_at=now)
        )
        db.commit()
        return result.rowcount == 1


def _lock_owned_job(db: Session, claim: ClaimedJob, settings: Settings):
    job = db.scalar(
        select(IndexingJob)
        .where(
            IndexingJob.id == claim.job_id,
            IndexingJob.status == "RUNNING",
            IndexingJob.locked_by == claim.claim_token,
            IndexingJob.heartbeat_at
            >= datetime.now(UTC)
            - timedelta(seconds=settings.INDEXING_LEASE_TIMEOUT_SECONDS),
        )
        .with_for_update()
    )
    if job is None:
        raise LeaseLost
    return job


def update_progress(
    claim: ClaimedJob,
    settings: Settings,
    stage: str,
    *,
    total_pages: int | None = None,
    extracted_pages: int | None = None,
    total_chunks: int | None = None,
    total_tokens: int | None = None,
    page_count_delta: int = 0,
    extracted_page_delta: int = 0,
    chunk_delta: int = 0,
    token_delta: int = 0,
    embedding_delta: int = 0,
    durations: dict[str, int] | None = None,
) -> None:
    with SessionLocal() as db:
        _lock_owned_job(db, claim, settings)
        run = db.scalar(
            select(IndexingRun)
            .where(IndexingRun.id == claim.run_id)
            .with_for_update()
        )
        if run is None:
            raise LeaseLost
        run.current_stage = stage
        if total_pages is not None:
            run.total_pages = total_pages
        if extracted_pages is not None:
            run.extracted_pages = extracted_pages
        if total_chunks is not None:
            run.total_chunks = total_chunks
        if total_tokens is not None:
            run.total_tokens = total_tokens
        run.total_pages += page_count_delta
        run.extracted_pages += extracted_page_delta
        run.total_chunks += chunk_delta
        run.total_tokens += token_delta
        run.total_embeddings += embedding_delta
        for field, value in (durations or {}).items():
            if hasattr(run, field):
                setattr(run, field, value)
        db.commit()


def _load_work(claim: ClaimedJob):
    with SessionLocal() as db:
        run = db.scalar(
            select(IndexingRun).where(
                IndexingRun.id == claim.run_id,
                IndexingRun.organization_id == claim.organization_id,
            )
        )
        version = db.scalar(
            select(DocumentVersion).where(
                DocumentVersion.id == claim.document_version_id,
                DocumentVersion.organization_id == claim.organization_id,
            )
        )
        if run is None or version is None:
            raise IndexingPipelineError(
                "INDEXING_SOURCE_NOT_FOUND",
                "The requested document version or run is no longer available.",
            )
        run_data = {
            "configuration_id": run.configuration_id,
            "configuration_snapshot": dict(run.configuration_snapshot),
        }
        detached_version = {
            "id": version.id,
            "organization_id": version.organization_id,
            "document_id": version.document_id,
            "storage_path": version.storage_path,
        }
        return run_data, detached_version


def _persist_page_batch(
    claim: ClaimedJob,
    settings: Settings,
    page_rows: list[dict],
) -> None:
    if not page_rows:
        return
    with SessionLocal() as db:
        _lock_owned_job(db, claim, settings)
        db.execute(insert(DocumentPage), page_rows)
        db.commit()


def _persist_chunk_batch(
    claim: ClaimedJob,
    settings: Settings,
    chunk_rows: list[dict],
    embedding_rows: list[dict],
) -> None:
    if not chunk_rows:
        return
    with SessionLocal() as db:
        _lock_owned_job(db, claim, settings)
        db.execute(insert(Chunk), chunk_rows)
        db.execute(insert(ChunkEmbedding), embedding_rows)
        run = db.get(IndexingRun, claim.run_id)
        run.total_chunks += len(chunk_rows)
        run.total_tokens += sum(row["token_count"] for row in chunk_rows)
        run.total_embeddings += len(embedding_rows)
        db.commit()


def _run_is_default_compatible(
    db: Session,
    claim: ClaimedJob,
    snapshot: dict,
    settings: Settings,
) -> bool:
    run = db.get(IndexingRun, claim.run_id)
    if run is None:
        return False
    configuration = db.scalar(
        select(IndexingConfiguration).where(
            IndexingConfiguration.organization_id == claim.organization_id,
            IndexingConfiguration.is_default.is_(True),
        )
    )
    if configuration is None or configuration.id != run.configuration_id:
        return False
    return _snapshot_matches_configuration(snapshot, configuration, settings)


def _finalize_success(
    claim: ClaimedJob,
    settings: Settings,
    *,
    version_id: uuid.UUID,
    snapshot: dict,
    chunk_count: int,
    token_count: int,
    timings: dict[str, int],
) -> None:
    now = datetime.now(UTC)
    with SessionLocal() as db:
        source = db.execute(
            select(DocumentVersion, Document)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(
                DocumentVersion.id == version_id,
                DocumentVersion.organization_id == claim.organization_id,
                Document.organization_id == claim.organization_id,
            )
            .with_for_update()
        ).first()
        job = _lock_owned_job(db, claim, settings)
        run = db.scalar(
            select(IndexingRun)
            .where(IndexingRun.id == claim.run_id)
            .with_for_update()
        )
        if run is None or source is None or source[1].lifecycle_status != "ACTIVE":
            _delete_partial_results(db, claim.run_id)
            if run is not None:
                run.status = "CANCELLED"
                run.current_stage = None
                run.completed_at = now
            job.status = "CANCELLED"
            job.locked_by = None
            job.locked_at = None
            job.heartbeat_at = None
            db.commit()
            return
        page_count = int(
            db.scalar(
                select(func.count()).select_from(DocumentPage).where(
                    DocumentPage.indexing_run_id == claim.run_id
                )
            )
            or 0
        )
        chunk_count_persisted = int(
            db.scalar(
                select(func.count()).select_from(Chunk).where(
                    Chunk.indexing_run_id == claim.run_id
                )
            )
            or 0
        )
        embedding_count = int(
            db.scalar(
                select(func.count())
                .select_from(ChunkEmbedding)
                .join(Chunk, Chunk.id == ChunkEmbedding.chunk_id)
                .where(Chunk.indexing_run_id == claim.run_id)
            )
            or 0
        )
        if (
            page_count != run.total_pages
            or chunk_count_persisted != chunk_count
            or embedding_count != chunk_count
        ):
            raise RuntimeError("Persisted indexing output failed completeness checks")
        extracted_page_count = int(
            db.scalar(
                select(func.count())
                .select_from(DocumentPage)
                .where(
                    DocumentPage.indexing_run_id == claim.run_id,
                    DocumentPage.extraction_status == "EXTRACTED",
                )
            )
            or 0
        )
        if extracted_page_count != run.extracted_pages:
            raise RuntimeError("Persisted page extraction counts do not match")
        version, _document = source
        run.status = "READY"
        run.current_stage = "COMPLETED"
        run.total_chunks = chunk_count
        run.total_tokens = token_count
        run.total_embeddings = chunk_count
        run.total_duration_ms = timings["total_duration_ms"]
        run.download_duration_ms = timings["download_duration_ms"]
        run.extraction_duration_ms = timings["extraction_duration_ms"]
        run.preprocessing_duration_ms = timings["preprocessing_duration_ms"]
        run.chunking_duration_ms = timings["chunking_duration_ms"]
        run.embedding_duration_ms = timings["embedding_duration_ms"]
        run.error_code = None
        run.error_message = None
        run.completed_at = now
        if _run_is_default_compatible(db, claim, snapshot, settings):
            version.processing_status = "READY"
            version.processing_error = None
            version.processed_at = now
        job.status = "COMPLETED"
        job.locked_by = None
        job.locked_at = None
        job.heartbeat_at = None
        job.last_error = None
        job.updated_at = now
        db.commit()


def _record_failure(
    claim: ClaimedJob,
    settings: Settings,
    code: str,
    message: str,
    *,
    transient: bool,
    durations: dict[str, int] | None = None,
) -> None:
    now = datetime.now(UTC)
    safe_message = message[:1900]
    with SessionLocal() as db:
        try:
            job = _lock_owned_job(db, claim, settings)
        except LeaseLost:
            return
        run = db.scalar(
            select(IndexingRun)
            .where(IndexingRun.id == claim.run_id)
            .with_for_update()
        )
        if run is None:
            return
        _delete_partial_results(db, claim.run_id)
        should_retry = transient and job.attempt_count < job.max_attempts
        run.status = "PENDING" if should_retry else "FAILED"
        run.current_stage = None
        run.total_pages = 0
        run.extracted_pages = 0
        run.total_chunks = 0
        run.total_tokens = 0
        run.total_embeddings = 0
        run.error_code = code[:100]
        run.error_message = safe_message
        run.completed_at = None if should_retry else now
        for field, value in (durations or {}).items():
            if hasattr(run, field):
                setattr(run, field, value)
        job.status = "QUEUED" if should_retry else "FAILED"
        job.available_at = now + timedelta(
            seconds=_backoff_seconds(job.attempt_count)
        )
        job.last_error = safe_message
        job.locked_by = None
        job.locked_at = None
        job.heartbeat_at = None
        job.updated_at = now
        version = db.scalar(
            select(DocumentVersion)
            .where(DocumentVersion.id == run.document_version_id)
            .with_for_update()
        )
        configuration = _default_configuration_for_run(db, run, settings)
        if (
            version is not None
            and configuration is not None
            and not _has_compatible_ready_run(
                db, version.id, configuration, settings
            )
        ):
            version.processing_status = "PENDING" if should_retry else "FAILED"
            version.processing_error = safe_message
            if not should_retry:
                version.processed_at = now
        db.commit()


async def _heartbeat_loop(
    claim: ClaimedJob,
    settings: Settings,
    lost_lease: asyncio.Event,
) -> None:
    while True:
        await asyncio.sleep(settings.INDEXING_HEARTBEAT_INTERVAL_SECONDS)
        try:
            if not await asyncio.to_thread(heartbeat, claim):
                lost_lease.set()
                return
        except Exception:
            logger.exception("Indexing heartbeat failed for job_id=%s", claim.job_id)
            lost_lease.set()
            return


async def process_claim(claim: ClaimedJob, settings: Settings) -> None:
    lost_lease = asyncio.Event()
    heartbeat_task = asyncio.create_task(
        _heartbeat_loop(claim, settings, lost_lease)
    )
    started = time.perf_counter()
    current_stage = "VALIDATING"
    stage_started = time.perf_counter()
    failed_stage_durations: dict[str, int] = {}
    stage_duration_fields = {
        "DOWNLOADING": "download_duration_ms",
        "EXTRACTING": "extraction_duration_ms",
        "PREPROCESSING": "preprocessing_duration_ms",
        "CHUNKING": "chunking_duration_ms",
        "EMBEDDING": "embedding_duration_ms",
    }

    def failure_durations() -> dict[str, int]:
        values = dict(failed_stage_durations)
        field = stage_duration_fields.get(current_stage)
        if field:
            values[field] = values.get(field, 0) + max(
                0, int((time.perf_counter() - stage_started) * 1000)
            )
        values["total_duration_ms"] = max(
            0, int((time.perf_counter() - started) * 1000)
        )
        return values

    async def fail(
        code: str,
        message: str,
        *,
        transient: bool,
    ) -> None:
        await asyncio.to_thread(
            _record_failure,
            claim,
            settings,
            code,
            message,
            transient=transient,
            durations=failure_durations(),
        )

    try:
        run_data, source = await asyncio.to_thread(_load_work, claim)
        snapshot = run_data["configuration_snapshot"]

        async def progress(
            stage: str,
            *,
            total_pages: int | None = None,
            extracted_pages: int | None = None,
            total_chunks: int | None = None,
            total_tokens: int | None = None,
        ) -> None:
            nonlocal current_stage, stage_started
            if lost_lease.is_set():
                raise LeaseLost
            now = time.perf_counter()
            if stage != current_stage:
                field = stage_duration_fields.get(current_stage)
                if field:
                    failed_stage_durations[field] = failed_stage_durations.get(
                        field, 0
                    ) + max(0, int((now - stage_started) * 1000))
                current_stage = stage
                stage_started = now
            await asyncio.to_thread(
                update_progress,
                claim,
                settings,
                stage,
                total_pages=total_pages,
                extracted_pages=extracted_pages,
                total_chunks=total_chunks,
                total_tokens=total_tokens,
            )

        try:
            tokenizer_bundle = await asyncio.to_thread(
                load_tokenizer_bundle,
                snapshot["embedding_model"],
                snapshot["tokenizer_revision"],
                str(settings.INDEXING_MODEL_CACHE_DIR.expanduser()),
            )
        except (ImportError, OSError, ValueError) as exc:
            raise EmbeddingError(
                "TOKENIZER_UNAVAILABLE",
                "The configured local tokenizer is unavailable.",
                transient=True,
            ) from exc

        version_stub = SimpleNamespace(
            id=source["id"],
            organization_id=source["organization_id"],
            storage_path=source["storage_path"],
        )
        storage = SupabaseDocumentStorage(settings)
        result = await run_indexing_pipeline(
            document_version=version_stub,
            configuration=snapshot,
            storage=storage,
            tokenizer=tokenizer_bundle.tokenizer,
            tokenizer_cache_dir=str(settings.INDEXING_MODEL_CACHE_DIR.expanduser()),
            progress=progress,
        )
        if lost_lease.is_set():
            raise LeaseLost
        await progress(
            "EMBEDDING",
            total_pages=result.total_pages,
            extracted_pages=result.extracted_pages,
        )
        embedding_started = time.perf_counter()
        vectors = await asyncio.to_thread(
            generate_embeddings,
            [chunk.content for chunk in result.chunks],
            settings,
            model_name=snapshot["embedding_model"],
            model_revision=snapshot["model_revision"],
            tokenizer_revision=snapshot["tokenizer_revision"],
            max_sequence_tokens=snapshot["max_sequence_tokens"],
        )
        embedding_duration_ms = max(
            0, int((time.perf_counter() - embedding_started) * 1000)
        )
        if len(vectors) != len(result.chunks):
            raise EmbeddingError(
                "EMBEDDING_COUNT_MISMATCH",
                "The embedding count does not match the generated chunks.",
            )
        await progress(
            "PERSISTING",
            total_pages=result.total_pages,
            extracted_pages=result.extracted_pages,
            total_chunks=0,
            total_tokens=0,
        )
        for offset in range(0, len(result.pages), settings.INDEXING_PERSIST_BATCH_SIZE):
            if lost_lease.is_set():
                raise LeaseLost
            batch = result.pages[offset : offset + settings.INDEXING_PERSIST_BATCH_SIZE]
            await asyncio.to_thread(
                _persist_page_batch,
                claim,
                settings,
                [
                    {
                        "id": uuid.uuid4(),
                        "organization_id": claim.organization_id,
                        "document_version_id": claim.document_version_id,
                        "indexing_run_id": claim.run_id,
                        "page_number": page.page_number,
                        "raw_text": page.raw_text,
                        "cleaned_text": page.cleaned_text,
                        "character_count": page.character_count,
                        "token_count": page.token_count,
                        "extraction_status": page.extraction_status,
                        "extraction_metadata": page.extraction_metadata,
                    }
                    for page in batch
                ],
            )
        for offset in range(0, len(result.chunks), settings.INDEXING_PERSIST_BATCH_SIZE):
            if lost_lease.is_set():
                raise LeaseLost
            chunk_batch = result.chunks[
                offset : offset + settings.INDEXING_PERSIST_BATCH_SIZE
            ]
            vector_batch = vectors[offset : offset + len(chunk_batch)]
            chunk_ids = [uuid.uuid4() for _ in chunk_batch]
            await asyncio.to_thread(
                _persist_chunk_batch,
                claim,
                settings,
                [
                    {
                        "id": chunk_id,
                        "organization_id": claim.organization_id,
                        "document_version_id": claim.document_version_id,
                        "indexing_run_id": claim.run_id,
                        "chunk_index": chunk.chunk_index,
                        "content": chunk.content,
                        "content_hash": chunk.content_hash,
                        "token_count": chunk.token_count,
                        "character_count": chunk.character_count,
                        "page_start": chunk.page_start,
                        "page_end": chunk.page_end,
                        "source_spans": chunk.source_spans,
                        "metadata": chunk.metadata,
                    }
                    for chunk_id, chunk in zip(chunk_ids, chunk_batch, strict=True)
                ],
                [
                    {
                        "id": uuid.uuid4(),
                        "organization_id": claim.organization_id,
                        "chunk_id": chunk_id,
                        "embedding_model": snapshot["embedding_model"],
                        "embedding_dimensions": 384,
                        "embedding": vector,
                    }
                    for chunk_id, vector in zip(chunk_ids, vector_batch, strict=True)
                ],
            )
        if lost_lease.is_set():
            raise LeaseLost
        timings = {
            "download_duration_ms": result.download_duration_ms,
            "extraction_duration_ms": result.extraction_duration_ms,
            "preprocessing_duration_ms": result.preprocessing_duration_ms,
            "chunking_duration_ms": result.chunking_duration_ms,
            "embedding_duration_ms": embedding_duration_ms,
            "total_duration_ms": max(0, int((time.perf_counter() - started) * 1000)),
        }
        await asyncio.to_thread(
            _finalize_success,
            claim,
            settings,
            version_id=source["id"],
            snapshot=snapshot,
            chunk_count=len(result.chunks),
            token_count=sum(chunk.token_count for chunk in result.chunks),
            timings=timings,
        )
    except LeaseLost:
        logger.info("Worker lost job lease job_id=%s", claim.job_id)
    except IndexingPipelineError as exc:
        await fail(
            exc.code,
            exc.message,
            transient=exc.code
            in {
                "SOURCE_FILE_UNAVAILABLE",
                "TEMPORARY_STORAGE_ERROR",
                "TOKENIZER_UNAVAILABLE",
            },
        )
    except EmbeddingError as exc:
        await fail(exc.code, exc.message, transient=exc.transient)
    except DocumentStorageError:
        await fail(
            "SOURCE_FILE_UNAVAILABLE",
            "The private PDF could not be retrieved for indexing.",
            transient=True,
        )
    except Exception:
        logger.exception("Unexpected indexing failure run_id=%s", claim.run_id)
        await fail(
            "INDEXING_INTERNAL_ERROR",
            "Indexing failed because of an internal worker error.",
            transient=True,
        )
    finally:
        heartbeat_task.cancel()
        try:
            await heartbeat_task
        except asyncio.CancelledError:
            pass


async def run_worker(
    settings: Settings,
    *,
    worker_identity: str | None = None,
    stop_event: asyncio.Event | None = None,
) -> None:
    identity = worker_identity or (
        f"{socket.gethostname()}:{os.getpid()}"
    )
    stopping = stop_event or asyncio.Event()
    logger.info("Indexing worker started identity=%s", identity)
    try:
        await asyncio.to_thread(_reconcile_statuses, settings)
    except Exception:
        logger.exception("Could not reconcile default indexing statuses")
    while not stopping.is_set():
        try:
            claim = await asyncio.to_thread(
                _claim_once,
                settings,
                identity,
            )
        except Exception:
            logger.exception("Indexing job claim failed")
            claim = None
        if claim is None:
            try:
                await asyncio.wait_for(
                    stopping.wait(),
                    timeout=settings.INDEXING_POLL_INTERVAL_SECONDS,
                )
            except TimeoutError:
                pass
            continue
        try:
            await process_claim(claim, settings)
        except Exception:
            logger.exception(
                "Indexing attempt cleanup failed job_id=%s", claim.job_id
            )
    logger.info("Indexing worker stopped identity=%s", identity)


def _claim_once(settings: Settings, worker_identity: str) -> ClaimedJob | None:
    with SessionLocal() as db:
        return claim_next_job(db, settings, worker_identity)


def _reconcile_statuses(settings: Settings) -> None:
    with SessionLocal() as db:
        reconcile_default_statuses(db, settings)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Infera indexing worker")
    parser.parse_args()
    settings = get_settings()
    logging.basicConfig(level=logging.INFO)

    async def serve() -> None:
        stopping = asyncio.Event()
        loop = asyncio.get_running_loop()
        for handled_signal in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(handled_signal, stopping.set)
            except NotImplementedError:
                signal.signal(handled_signal, lambda *_: stopping.set())
        await run_worker(settings, stop_event=stopping)

    asyncio.run(serve())


if __name__ == "__main__":
    main()
