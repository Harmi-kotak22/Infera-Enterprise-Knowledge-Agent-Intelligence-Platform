import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SearchMode = Literal["EXACT", "APPROXIMATE"]


class RetrievalMetadataFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_category: Annotated[str | None, Field(max_length=100)] = None
    document_tags: list[Annotated[str, Field(min_length=1, max_length=50)]] = Field(
        default_factory=list,
        max_length=10,
    )

    @field_validator("document_category")
    @classmethod
    def normalize_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @field_validator("document_tags")
    @classmethod
    def normalize_tags(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]
        if any(not value for value in normalized):
            raise ValueError("Document tags cannot be blank")
        return list(dict.fromkeys(normalized))


class SemanticRetrievalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, Field(min_length=1, max_length=20000)]
    top_k: Annotated[int, Field(ge=1, le=20)] = 5
    minimum_similarity: Annotated[float | None, Field(ge=-1.0, le=1.0)] = None
    search_mode: SearchMode = "EXACT"
    configuration_id: uuid.UUID | None = None
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    metadata_filters: RetrievalMetadataFilters = Field(
        default_factory=RetrievalMetadataFilters
    )

    @field_validator("query")
    @classmethod
    def reject_blank_query(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Query must contain searchable text")
        return value

    @field_validator("document_ids")
    @classmethod
    def unique_document_ids(
        cls,
        values: list[uuid.UUID] | None,
    ) -> list[uuid.UUID] | None:
        if values is not None and len(values) != len(set(values)):
            raise ValueError("Document IDs must be unique")
        return values


class RetrievedChunk(BaseModel):
    chunk_id: uuid.UUID
    rank: int
    content: str
    cosine_distance: float
    cosine_similarity: float
    document_id: uuid.UUID
    document_title: str
    document_version_id: uuid.UUID
    version_number: int
    indexing_run_id: uuid.UUID
    configuration_id: uuid.UUID
    source_page_numbers: list[int]
    source_spans: list[dict[str, Any]]
    token_count: int
    character_count: int
    embedding_model: str
    embedding_dimensions: int
    model_revision: str
    tokenizer_revision: str


class EffectiveRetrievalOptions(BaseModel):
    top_k: int
    minimum_similarity: float | None
    search_mode: SearchMode
    configuration_id: uuid.UUID
    configuration_name: str
    document_ids: list[uuid.UUID] | None
    metadata_filters: RetrievalMetadataFilters


class RetrievalDiagnostics(BaseModel):
    exhaustive: bool
    approximate_filtering_may_underfill: bool
    empty_reason: Literal["NO_COMPATIBLE_AUTHORIZED_CONTENT"] | None = None


class SemanticRetrievalResponse(BaseModel):
    results: list[RetrievedChunk]
    result_count: int
    query_token_count: int
    query_input_token_count: int
    effective_options: EffectiveRetrievalOptions
    query_processing_duration_ms: int
    query_embedding_duration_ms: int
    database_retrieval_duration_ms: int
    total_duration_ms: int
    diagnostics: RetrievalDiagnostics
