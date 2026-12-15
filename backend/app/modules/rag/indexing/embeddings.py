from __future__ import annotations

import math
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from app.core.config import Settings
from app.modules.rag.indexing.tokenization import (
    encode_text,
    load_tokenizer_bundle,
)
from app.modules.rag.models import (
    SUPPORTED_EMBEDDING_DIMENSIONS,
    SUPPORTED_EMBEDDING_MODEL,
)


class EmbeddingError(Exception):
    def __init__(self, code: str, message: str, *, transient: bool = False):
        self.code = code
        self.message = message
        self.transient = transient
        super().__init__(message)


@lru_cache(maxsize=2)
def _load_model(
    model_name: str,
    model_revision: str,
    tokenizer_revision: str,
    cache_dir: str,
    device: str,
    max_sequence_tokens: int,
):
    if model_name != SUPPORTED_EMBEDDING_MODEL or device != "cpu":
        raise EmbeddingError("UNSUPPORTED_EMBEDDING_MODEL", "Unsupported local model")
    try:
        import torch
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(
            model_name,
            device="cpu",
            cache_folder=cache_dir,
            model_kwargs={"revision": model_revision},
            processor_kwargs={"revision": tokenizer_revision},
        )
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        raise EmbeddingError(
            "EMBEDDING_MODEL_UNAVAILABLE",
            "The local embedding model could not be loaded.",
            transient=True,
        ) from exc
    if model.get_embedding_dimension() != SUPPORTED_EMBEDDING_DIMENSIONS:
        raise EmbeddingError(
            "INVALID_EMBEDDING_DIMENSIONS",
            "The local model returned an unsupported embedding dimension.",
        )
    model.max_seq_length = max_sequence_tokens
    torch.set_num_threads(max(1, torch.get_num_threads()))
    return model


def generate_embeddings(
    texts: Sequence[str],
    settings: Settings,
    *,
    model_name: str = SUPPORTED_EMBEDDING_MODEL,
    model_revision: str | None = None,
    tokenizer_revision: str | None = None,
    max_sequence_tokens: int | None = None,
) -> list[list[float]]:
    if not texts:
        return []
    model_revision = model_revision or settings.INDEXING_MODEL_REVISION
    tokenizer_revision = tokenizer_revision or settings.INDEXING_TOKENIZER_REVISION
    try:
        bundle = load_tokenizer_bundle(
            model_name,
            tokenizer_revision,
            str(Path(settings.INDEXING_MODEL_CACHE_DIR).expanduser()),
        )
    except (ImportError, OSError, ValueError) as exc:
        raise EmbeddingError(
            "TOKENIZER_UNAVAILABLE",
            "The local embedding tokenizer could not be loaded.",
            transient=True,
        ) from exc

    sequence_limit = min(
        max_sequence_tokens or settings.INDEXING_MAX_SEQUENCE_TOKENS,
        bundle.max_sequence_length,
    )
    for index, text in enumerate(texts):
        token_ids, _ = encode_text(text, bundle.tokenizer)
        if len(token_ids) + bundle.special_token_count > sequence_limit:
            raise EmbeddingError(
                "EMBEDDING_INPUT_TOO_LONG",
                f"Chunk {index} exceeds the {sequence_limit}-token model input limit.",
            )

    try:
        model = _load_model(
            model_name,
            model_revision,
            tokenizer_revision,
            str(Path(settings.INDEXING_MODEL_CACHE_DIR).expanduser()),
            settings.INDEXING_DEVICE,
            sequence_limit,
        )
        vectors = model.encode(
            list(texts),
            batch_size=settings.INDEXING_BATCH_SIZE,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
    except EmbeddingError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise EmbeddingError(
            "EMBEDDING_GENERATION_FAILED",
            "Local embedding generation failed.",
            transient=True,
        ) from exc

    if len(vectors) != len(texts):
        raise EmbeddingError(
            "EMBEDDING_COUNT_MISMATCH",
            "The embedding model returned an unexpected number of vectors.",
        )
    result: list[list[float]] = []
    for vector in vectors:
        values = [float(value) for value in vector]
        if len(values) != SUPPORTED_EMBEDDING_DIMENSIONS or not all(
            math.isfinite(value) for value in values
        ):
            raise EmbeddingError(
                "INVALID_EMBEDDING",
                "The local embedding model returned an invalid vector.",
            )
        norm = math.sqrt(sum(value * value for value in values))
        if not math.isclose(norm, 1.0, rel_tol=1e-4, abs_tol=1e-4):
            raise EmbeddingError(
                "EMBEDDING_NOT_NORMALIZED",
                "The local embedding model returned a non-normalized vector.",
            )
        result.append(values)
    return result
