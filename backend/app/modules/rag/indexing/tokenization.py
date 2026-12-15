from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

from app.modules.rag.models import (
    SUPPORTED_EMBEDDING_DIMENSIONS,
    SUPPORTED_EMBEDDING_MODEL,
)

MAX_EMBEDDING_SEQUENCE_TOKENS = 256


class TokenizerProtocol(Protocol):
    model_max_length: int

    def num_special_tokens_to_add(self, pair: bool = False) -> int: ...

    def __call__(
        self,
        text: str,
        *,
        add_special_tokens: bool,
        return_offsets_mapping: bool,
        truncation: bool,
    ) -> dict[str, list]: ...


@dataclass(frozen=True)
class TokenizerBundle:
    tokenizer: TokenizerProtocol
    max_sequence_length: int
    special_token_count: int

    @property
    def max_content_tokens(self) -> int:
        return (
            min(self.max_sequence_length, MAX_EMBEDDING_SEQUENCE_TOKENS)
            - self.special_token_count
        )


@lru_cache(maxsize=1)
def load_tokenizer_bundle(
    model_name: str = SUPPORTED_EMBEDDING_MODEL,
    revision: str = "main",
    cache_dir: str | None = None,
) -> TokenizerBundle:
    if model_name != SUPPORTED_EMBEDDING_MODEL:
        raise ValueError(f"Unsupported embedding model: {model_name}")
    from transformers import AutoConfig, AutoTokenizer

    model_config = AutoConfig.from_pretrained(
        model_name, revision=revision, cache_dir=cache_dir
    )
    tokenizer = AutoTokenizer.from_pretrained(
        model_name, revision=revision, use_fast=True, cache_dir=cache_dir
    )
    if not tokenizer.is_fast:
        raise ValueError("The supported embedding model requires a fast tokenizer")
    configured_limit = getattr(model_config, "max_position_embeddings", None)
    tokenizer_limit = tokenizer.model_max_length
    limits = [
        value
        for value in (configured_limit, tokenizer_limit)
        if isinstance(value, int) and 0 < value < 1_000_000
    ]
    if not limits:
        raise ValueError("The embedding model maximum sequence length is unavailable")
    max_sequence_length = min(limits)
    special_token_count = tokenizer.num_special_tokens_to_add(pair=False)
    if max_sequence_length <= special_token_count:
        raise ValueError("The tokenizer special tokens exceed the model input limit")
    if SUPPORTED_EMBEDDING_DIMENSIONS != 384:
        raise ValueError("The configured embedding dimensions are unsupported")
    return TokenizerBundle(
        tokenizer=tokenizer,
        max_sequence_length=max_sequence_length,
        special_token_count=special_token_count,
    )


def encode_text(
    text: str,
    tokenizer: TokenizerProtocol | None = None,
) -> tuple[list[int], list[tuple[int, int]]]:
    selected = tokenizer or load_tokenizer_bundle().tokenizer
    encoded = selected(
        text,
        add_special_tokens=False,
        return_offsets_mapping=True,
        truncation=False,
    )
    return list(encoded["input_ids"]), [
        (int(start), int(end)) for start, end in encoded["offset_mapping"]
    ]


def validate_chunk_limits(
    chunk_size: int,
    chunk_overlap: int,
    model_name: str = SUPPORTED_EMBEDDING_MODEL,
) -> None:
    bundle = load_tokenizer_bundle(model_name)
    if chunk_size <= 0 or chunk_size > bundle.max_content_tokens:
        raise ValueError(
            "Chunk size must be positive and leave room for model special tokens "
            f"(maximum content tokens: {bundle.max_content_tokens})"
        )
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError(
            "Chunk overlap must be non-negative and smaller than chunk size"
        )
