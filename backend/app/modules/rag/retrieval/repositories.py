from __future__ import annotations

import uuid

from sqlalchemy import and_, case, cast, desc, func, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.modules.documents.authorization import (
    DocumentAccess,
    document_visibility_filter,
)
from app.modules.documents.models import Document, DocumentVersion
from app.modules.rag.models import (
    Chunk,
    ChunkEmbedding,
    DocumentPage,
    IndexingConfiguration,
    IndexingRun,
)
from app.modules.rag.retrieval.schemas import RetrievalMetadataFilters, SearchMode


def build_retrieval_statement(
    access: DocumentAccess,
    configuration: IndexingConfiguration,
    settings,
    query_vector: list[float],
    *,
    top_k: int,
    minimum_similarity: float | None,
    document_ids: list[uuid.UUID] | None,
    metadata_filters: RetrievalMetadataFilters,
):
    organization_id = access.organization_id
    page_counts = (
        select(
            DocumentPage.indexing_run_id.label("run_id"),
            func.count(DocumentPage.id).label("page_count"),
            func.sum(
                case(
                    (DocumentPage.extraction_status == "EXTRACTED", 1),
                    else_=0,
                )
            ).label("extracted_page_count"),
        )
        .where(DocumentPage.organization_id == organization_id)
        .group_by(DocumentPage.indexing_run_id)
        .subquery("retrieval_page_counts")
    )
    chunk_counts = (
        select(
            Chunk.indexing_run_id.label("run_id"),
            func.count(Chunk.id).label("chunk_count"),
        )
        .where(Chunk.organization_id == organization_id)
        .group_by(Chunk.indexing_run_id)
        .subquery("retrieval_chunk_counts")
    )
    embedding_counts = (
        select(
            Chunk.indexing_run_id.label("run_id"),
            func.count(ChunkEmbedding.id).label("embedding_count"),
        )
        .join(Chunk, Chunk.id == ChunkEmbedding.chunk_id)
        .where(
            ChunkEmbedding.organization_id == organization_id,
            Chunk.organization_id == organization_id,
        )
        .group_by(Chunk.indexing_run_id)
        .subquery("retrieval_embedding_counts")
    )

    snapshot = IndexingRun.configuration_snapshot
    compatible_snapshot = (
        snapshot["chunking_strategy"].as_string() == configuration.chunking_strategy,
        snapshot["chunk_size"].as_integer() == configuration.chunk_size,
        snapshot["chunk_overlap"].as_integer() == configuration.chunk_overlap,
        snapshot["embedding_model"].as_string() == configuration.embedding_model,
        snapshot["embedding_dimensions"].as_integer()
        == configuration.embedding_dimensions,
        snapshot["preprocessing_version"].as_string()
        == configuration.preprocessing_version,
        snapshot["model_revision"].as_string() == settings.INDEXING_MODEL_REVISION,
        snapshot["tokenizer_revision"].as_string()
        == settings.INDEXING_TOKENIZER_REVISION,
        snapshot["max_sequence_tokens"].as_integer()
        == settings.INDEXING_MAX_SEQUENCE_TOKENS,
    )
    eligible_runs = (
        select(
            IndexingRun.id.label("run_id"),
            IndexingRun.document_version_id.label("document_version_id"),
            func.row_number()
            .over(
                partition_by=IndexingRun.document_version_id,
                order_by=(desc(IndexingRun.created_at), desc(IndexingRun.id)),
            )
            .label("run_rank"),
        )
        .join(
            page_counts,
            page_counts.c.run_id == IndexingRun.id,
        )
        .join(
            chunk_counts,
            chunk_counts.c.run_id == IndexingRun.id,
        )
        .join(
            embedding_counts,
            embedding_counts.c.run_id == IndexingRun.id,
        )
        .join(
            DocumentVersion,
            (DocumentVersion.id == IndexingRun.document_version_id)
            & (DocumentVersion.organization_id == IndexingRun.organization_id),
        )
        .where(
            IndexingRun.organization_id == organization_id,
            IndexingRun.configuration_id == configuration.id,
            IndexingRun.status == "READY",
            IndexingRun.model_revision == settings.INDEXING_MODEL_REVISION,
            IndexingRun.tokenizer_revision == settings.INDEXING_TOKENIZER_REVISION,
            *compatible_snapshot,
            IndexingRun.total_pages == DocumentVersion.page_count,
            IndexingRun.total_pages == page_counts.c.page_count,
            IndexingRun.extracted_pages == page_counts.c.extracted_page_count,
            IndexingRun.total_chunks == chunk_counts.c.chunk_count,
            IndexingRun.total_embeddings == embedding_counts.c.embedding_count,
            IndexingRun.total_chunks == IndexingRun.total_embeddings,
            IndexingRun.total_chunks > 0,
            IndexingRun.extracted_pages > 0,
        )
        .subquery("retrieval_eligible_runs")
    )

    distance = ChunkEmbedding.embedding.cosine_distance(query_vector).label(
        "cosine_distance"
    )
    statement = (
        select(
            Chunk,
            Document,
            DocumentVersion,
            IndexingRun,
            IndexingConfiguration,
            ChunkEmbedding,
            distance,
        )
        .select_from(Chunk)
        .join(
            DocumentVersion,
            (DocumentVersion.id == Chunk.document_version_id)
            & (DocumentVersion.organization_id == Chunk.organization_id),
        )
        .join(
            Document,
            (Document.id == DocumentVersion.document_id)
            & (Document.organization_id == DocumentVersion.organization_id),
        )
        .join(
            IndexingRun,
            (IndexingRun.id == Chunk.indexing_run_id)
            & (IndexingRun.document_version_id == DocumentVersion.id)
            & (IndexingRun.organization_id == Chunk.organization_id),
        )
        .join(
            eligible_runs,
            and_(
                eligible_runs.c.run_id == IndexingRun.id,
                eligible_runs.c.run_rank == 1,
            ),
        )
        .join(
            IndexingConfiguration,
            (IndexingConfiguration.id == IndexingRun.configuration_id)
            & (IndexingConfiguration.organization_id == IndexingRun.organization_id),
        )
        .join(
            ChunkEmbedding,
            (ChunkEmbedding.chunk_id == Chunk.id)
            & (ChunkEmbedding.organization_id == Chunk.organization_id),
        )
        .where(
            Chunk.organization_id == organization_id,
            DocumentVersion.organization_id == organization_id,
            Document.organization_id == organization_id,
            IndexingRun.organization_id == organization_id,
            IndexingConfiguration.organization_id == organization_id,
            ChunkEmbedding.organization_id == organization_id,
            Document.lifecycle_status == "ACTIVE",
            Document.current_version_id == DocumentVersion.id,
            IndexingRun.status == "READY",
            IndexingConfiguration.id == configuration.id,
            ChunkEmbedding.embedding_model == configuration.embedding_model,
            ChunkEmbedding.embedding_dimensions == configuration.embedding_dimensions,
            *document_visibility_filter(access),
        )
    )
    if document_ids:
        statement = statement.where(Document.id.in_(document_ids))
    if metadata_filters.document_category:
        statement = statement.where(
            Document.category == metadata_filters.document_category
        )
    if metadata_filters.document_tags:
        statement = statement.where(
            cast(Document.tags, JSONB).contains(metadata_filters.document_tags)
        )
    if minimum_similarity is not None:
        statement = statement.where(distance <= 1.0 - minimum_similarity)
    return statement.order_by(distance.asc(), Chunk.id.asc()).limit(top_k)


def retrieve_chunks(
    db: Session,
    access: DocumentAccess,
    configuration: IndexingConfiguration,
    settings,
    query_vector: list[float],
    *,
    top_k: int,
    minimum_similarity: float | None,
    search_mode: SearchMode,
    document_ids: list[uuid.UUID] | None,
    metadata_filters: RetrievalMetadataFilters,
):
    if search_mode == "EXACT":
        db.execute(text("SET LOCAL enable_indexscan = off"))
    statement = build_retrieval_statement(
        access,
        configuration,
        settings,
        query_vector,
        top_k=top_k,
        minimum_similarity=minimum_similarity,
        document_ids=document_ids,
        metadata_filters=metadata_filters,
    )
    return db.execute(statement).all()
