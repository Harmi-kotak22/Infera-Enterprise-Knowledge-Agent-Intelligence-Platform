import hashlib
import re
from dataclasses import dataclass
from typing import Any, Literal

from app.modules.rag.indexing.tokenization import (
    TokenizerProtocol,
    encode_text,
    load_tokenizer_bundle,
)

ChunkingStrategy = Literal["FIXED_SIZE", "RECURSIVE"]


@dataclass(frozen=True)
class ChunkRecord:
    chunk_index: int
    content: str
    content_hash: str
    token_count: int
    character_count: int
    page_start: int
    page_end: int
    source_spans: list[dict[str, int]]
    metadata: dict[str, Any]


def _chunk_char_offsets(
    text: str,
    offsets: list[tuple[int, int]],
    start_token: int,
    end_token: int,
) -> tuple[int, int]:
    start_char = 0 if start_token == 0 else offsets[start_token][0]
    end_char = len(text) if end_token == len(offsets) else offsets[end_token][0]
    return start_char, end_char


def _fixed_windows(token_count: int, size: int, overlap: int):
    start = 0
    while start < token_count:
        end = min(start + size, token_count)
        yield start, end
        if end == token_count:
            return
        start = end - overlap


def _boundary_priority(
    text: str,
    offsets: list[tuple[int, int]],
    boundary_token: int,
) -> int | None:
    left = offsets[boundary_token - 1][1]
    right = offsets[boundary_token][0]
    gap = text[left:right]
    if "\n" not in gap and "\r" not in gap and not gap.isspace():
        return None
    if re.search(r"\n[ \t]*\n", gap):
        return 0
    if "\n" in gap or "\r" in gap:
        return 1
    position = left - 1
    while position >= 0 and text[position].isspace():
        position -= 1
    while position >= 0 and text[position] in "\"')]}":
        position -= 1
    if position >= 0 and text[position] in ".!?":
        return 2
    if gap.isspace():
        return 3
    return None


def _recursive_windows(
    text: str,
    offsets: list[tuple[int, int]],
    size: int,
    overlap: int,
):
    token_count = len(offsets)
    start = 0
    while start < token_count:
        max_end = min(start + size, token_count)
        if max_end == token_count:
            yield start, max_end
            return

        minimum_preferred_end = start + max(1, size // 2)
        candidates = [
            (priority, boundary)
            for boundary in range(start + 1, max_end + 1)
            if (priority := _boundary_priority(text, offsets, boundary)) is not None
        ]
        preferred = [
            candidate
            for candidate in candidates
            if candidate[1] >= minimum_preferred_end
        ]
        if preferred:
            best_priority = min(priority for priority, _ in preferred)
            end = max(
                boundary
                for priority, boundary in preferred
                if priority == best_priority
            )
        else:
            end = max_end
        if end <= start:
            end = min(start + size, token_count)
        yield start, end
        if end == token_count:
            return
        start = max(start + 1, end - overlap)


def chunk_page(
    *,
    text: str,
    page_number: int,
    chunk_size: int,
    chunk_overlap: int,
    strategy: ChunkingStrategy,
    preprocessing_version: str,
    tokenizer: TokenizerProtocol | None = None,
    first_chunk_index: int = 0,
) -> list[ChunkRecord]:
    """Chunk cleaned page text; source offsets use Unicode code points in that text."""
    if not text.strip():
        return []
    if chunk_size <= 0 or chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("Invalid chunk size or overlap")
    if strategy not in {"FIXED_SIZE", "RECURSIVE"}:
        raise ValueError(f"Unsupported chunking strategy: {strategy}")

    selected_tokenizer = tokenizer or load_tokenizer_bundle().tokenizer
    token_ids, offsets = encode_text(text, selected_tokenizer)
    if not token_ids:
        return []
    windows = (
        _fixed_windows(len(token_ids), chunk_size, chunk_overlap)
        if strategy == "FIXED_SIZE"
        else _recursive_windows(text, offsets, chunk_size, chunk_overlap)
    )

    chunks = []
    for local_index, (start_token, end_token) in enumerate(windows):
        start_char, end_char = _chunk_char_offsets(
            text, offsets, start_token, end_token
        )
        content = text[start_char:end_char]
        if not content.strip():
            continue
        spans = [
            {
                "page_number": page_number,
                "start_char": start_char,
                "end_char": end_char,
            }
        ]
        chunks.append(
            ChunkRecord(
                chunk_index=first_chunk_index + local_index,
                content=content,
                content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
                token_count=end_token - start_token,
                character_count=len(content),
                page_start=page_number,
                page_end=page_number,
                source_spans=spans,
                metadata={
                    "chunking_strategy": strategy,
                    "page_number": page_number,
                    "preprocessing_version": preprocessing_version,
                    "offset_coordinate_system": "cleaned_page_text_characters",
                    "offset_unit": "Unicode code points",
                },
            )
        )
    return chunks
