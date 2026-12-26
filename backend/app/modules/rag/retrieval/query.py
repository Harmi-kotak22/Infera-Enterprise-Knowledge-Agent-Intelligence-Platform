from __future__ import annotations

import math
import re
import threading
import time
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from fastapi import status

from app.core.config import Settings
from app.modules.rag.indexing.embeddings import EmbeddingError, generate_embeddings
from app.modules.rag.indexing.tokenization import (
    encode_text,
    load_tokenizer_bundle,
)


class RetrievalError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = status.HTTP_422_UNPROCESSABLE_CONTENT,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


@dataclass(frozen=True)
class QueryEmbedding:
    vector: list[float]
    normalized_query: str
    token_count: int
    input_token_count: int
    processing_duration_ms: int
    embedding_duration_ms: int


def normalize_query(query: str) -> str:
    normalized = unicodedata.normalize("NFC", query)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    normalized = "".join(
        character
        for character in normalized
        if character in "\n\t" or unicodedata.category(character) != "Cc"
    )
    normalized = re.sub(r"[^\S\n]+", " ", normalized)
    return normalized.strip()


@lru_cache(maxsize=8)
def _embedding_limiter(concurrency: int) -> threading.BoundedSemaphore:
    return threading.BoundedSemaphore(concurrency)


def embed_query(
    query: str,
    settings: Settings,
    *,
    model_name: str,
    model_revision: str,
    tokenizer_revision: str,
    max_sequence_tokens: int,
) -> QueryEmbedding:
    started = time.perf_counter()
    if len(query) > settings.RETRIEVAL_MAX_QUERY_CHARACTERS:
        raise RetrievalError(
            "QUERY_TOO_LONG",
            "Query exceeds the configured character limit.",
        )
    normalized = normalize_query(query)
    if not normalized:
        raise RetrievalError("EMPTY_QUERY", "Query must contain searchable text.")
    if len(normalized) > settings.RETRIEVAL_MAX_QUERY_CHARACTERS:
        raise RetrievalError(
            "QUERY_TOO_LONG",
            "Query exceeds the configured character limit.",
        )

    cache_dir = str(Path(settings.INDEXING_MODEL_CACHE_DIR).expanduser())
    try:
        bundle = load_tokenizer_bundle(
            model_name,
            tokenizer_revision,
            cache_dir,
        )
    except (ImportError, OSError, ValueError) as exc:
        raise RetrievalError(
            "QUERY_TOKENIZER_UNAVAILABLE",
            "The local query tokenizer is unavailable.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc

    sequence_limit = min(max_sequence_tokens, bundle.max_sequence_length)
    token_ids, _ = encode_text(normalized, bundle.tokenizer)
    input_token_count = len(token_ids) + bundle.special_token_count
    processing_duration_ms = max(
        0,
        int((time.perf_counter() - started) * 1000),
    )
    if input_token_count > sequence_limit:
        raise RetrievalError(
            "QUERY_TOO_LONG",
            f"Query exceeds the model input limit of {sequence_limit} tokens, "
            f"including special tokens ({bundle.special_token_count} special tokens).",
        )

    embedding_started = time.perf_counter()
    try:
        with _embedding_limiter(settings.RETRIEVAL_EMBEDDING_CONCURRENCY):
            vectors = generate_embeddings(
                [normalized],
                settings,
                model_name=model_name,
                model_revision=model_revision,
                tokenizer_revision=tokenizer_revision,
                max_sequence_tokens=sequence_limit,
            )
    except EmbeddingError as exc:
        if exc.code == "EMBEDDING_INPUT_TOO_LONG":
            raise RetrievalError("QUERY_TOO_LONG", "Query exceeds the model input limit.") from exc
        raise RetrievalError(
            exc.code,
            "Local query embedding is unavailable.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc

    embedding_duration_ms = max(
        0,
        int((time.perf_counter() - embedding_started) * 1000),
    )
    if len(vectors) != 1 or len(vectors[0]) != 384:
        raise RetrievalError(
            "INVALID_QUERY_EMBEDDING",
            "The local embedding model returned an invalid query vector.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    vector = vectors[0]
    if not all(math.isfinite(value) for value in vector):
        raise RetrievalError(
            "INVALID_QUERY_EMBEDDING",
            "The local embedding model returned an invalid query vector.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    return QueryEmbedding(
        vector=vector,
        normalized_query=normalized,
        token_count=len(token_ids),
        input_token_count=input_token_count,
        processing_duration_ms=processing_duration_ms,
        embedding_duration_ms=embedding_duration_ms,
    )
