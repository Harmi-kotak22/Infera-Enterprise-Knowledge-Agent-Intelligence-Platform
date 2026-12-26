from __future__ import annotations

import time
import uuid

from fastapi import status
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.documents.authorization import DocumentAccess
from app.modules.rag.models import IndexingConfiguration
from app.modules.rag.retrieval import repositories
from app.modules.rag.retrieval.query import RetrievalError, embed_query
from app.modules.rag.retrieval.schemas import (
    EffectiveRetrievalOptions,
    RetrievalDiagnostics,
    RetrievedChunk,
    SemanticRetrievalRequest,
    SemanticRetrievalResponse,
)


def _resolve_configuration(
    db: Session,
    access: DocumentAccess,
    requested_id: uuid.UUID | None,
) -> IndexingConfiguration:
    statement = select(IndexingConfiguration).where(
        IndexingConfiguration.organization_id == access.organization_id,
        or_(
            IndexingConfiguration.is_default.is_(True),
            IndexingConfiguration.id == requested_id,
        )
        if requested_id is not None
        else IndexingConfiguration.is_default.is_(True),
    )
    configurations = db.scalars(statement).all()
    default_configuration = next(
        (configuration for configuration in configurations if configuration.is_default),
        None,
    )
    if default_configuration is None:
        raise RetrievalError(
            "DEFAULT_CONFIGURATION_NOT_FOUND",
            "This organization does not have a default indexing configuration.",
            status_code=status.HTTP_409_CONFLICT,
        )
    if requested_id is None:
        return default_configuration

    selected = next(
        (configuration for configuration in configurations if configuration.id == requested_id),
        None,
    )
    if selected is None:
        raise RetrievalError(
            "INDEXING_CONFIGURATION_NOT_FOUND",
            "Indexing configuration was not found in this organization.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if not access.is_admin and selected.id != default_configuration.id:
        raise RetrievalError(
            "ALTERNATIVE_CONFIGURATION_FORBIDDEN",
            "Organization members may retrieve with the current default configuration only.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return selected


def _retrieved_chunk(
    row,
    rank: int,
) -> RetrievedChunk:
    chunk, document, version, run, configuration, embedding, distance = row
    snapshot = run.configuration_snapshot
    source_pages = sorted(
        {
            int(span["page_number"])
            for span in chunk.source_spans
            if isinstance(span, dict) and "page_number" in span
        }
    )
    if not source_pages:
        source_pages = list(range(chunk.page_start, chunk.page_end + 1))
    cosine_distance = float(distance)
    return RetrievedChunk(
        chunk_id=chunk.id,
        rank=rank,
        content=chunk.content,
        cosine_distance=cosine_distance,
        cosine_similarity=max(-1.0, min(1.0, 1.0 - cosine_distance)),
        document_id=document.id,
        document_title=document.title,
        document_version_id=version.id,
        version_number=version.version_number,
        indexing_run_id=run.id,
        configuration_id=configuration.id,
        source_page_numbers=source_pages,
        source_spans=chunk.source_spans,
        token_count=chunk.token_count,
        character_count=chunk.character_count,
        embedding_model=embedding.embedding_model,
        embedding_dimensions=embedding.embedding_dimensions,
        model_revision=run.model_revision or snapshot["model_revision"],
        tokenizer_revision=run.tokenizer_revision or snapshot["tokenizer_revision"],
    )


def semantic_retrieve(
    db: Session,
    access: DocumentAccess,
    settings: Settings,
    request: SemanticRetrievalRequest,
) -> SemanticRetrievalResponse:
    total_started = time.perf_counter()
    try:
        configuration = _resolve_configuration(
            db,
            access,
            request.configuration_id,
        )
        db.commit()
    except RetrievalError:
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise RetrievalError(
            "RETRIEVAL_CONFIGURATION_UNAVAILABLE",
            "Indexing configuration could not be loaded.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc

    query_embedding = embed_query(
        request.query,
        settings,
        model_name=configuration.embedding_model,
        model_revision=settings.INDEXING_MODEL_REVISION,
        tokenizer_revision=settings.INDEXING_TOKENIZER_REVISION,
        max_sequence_tokens=settings.INDEXING_MAX_SEQUENCE_TOKENS,
    )
    retrieval_started = time.perf_counter()
    try:
        rows = repositories.retrieve_chunks(
            db,
            access,
            configuration,
            settings,
            query_embedding.vector,
            top_k=request.top_k,
            minimum_similarity=request.minimum_similarity,
            search_mode=request.search_mode,
            document_ids=request.document_ids,
            metadata_filters=request.metadata_filters,
        )
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise RetrievalError(
            "VECTOR_RETRIEVAL_FAILED",
            "The authorized vector search could not be completed.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc
    database_duration_ms = max(
        0,
        int((time.perf_counter() - retrieval_started) * 1000),
    )

    results = [
        _retrieved_chunk(row, rank)
        for rank, row in enumerate(rows, start=1)
    ]
    approximate = request.search_mode == "APPROXIMATE"
    return SemanticRetrievalResponse(
        results=results,
        result_count=len(results),
        query_token_count=query_embedding.token_count,
        query_input_token_count=query_embedding.input_token_count,
        effective_options=EffectiveRetrievalOptions(
            top_k=request.top_k,
            minimum_similarity=request.minimum_similarity,
            search_mode=request.search_mode,
            configuration_id=configuration.id,
            configuration_name=configuration.name,
            document_ids=request.document_ids,
            metadata_filters=request.metadata_filters,
        ),
        query_processing_duration_ms=query_embedding.processing_duration_ms,
        query_embedding_duration_ms=query_embedding.embedding_duration_ms,
        database_retrieval_duration_ms=database_duration_ms,
        total_duration_ms=max(
            0,
            int((time.perf_counter() - total_started) * 1000),
        ),
        diagnostics=RetrievalDiagnostics(
            exhaustive=not approximate,
            approximate_filtering_may_underfill=approximate,
            empty_reason=(
                None
                if results
                else "NO_COMPATIBLE_AUTHORIZED_CONTENT"
            ),
        ),
    )
