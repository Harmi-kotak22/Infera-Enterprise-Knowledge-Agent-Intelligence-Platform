import asyncio
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.modules.documents.models import DocumentVersion
from app.modules.documents.storage import (
    DocumentStorageError,
    SupabaseDocumentStorage,
)
from app.modules.rag.indexing.chunking import ChunkRecord, chunk_page
from app.modules.rag.indexing.extraction import (
    ExtractedPage,
    ExtractionError,
    PageText,
    extract_pdf_pages,
)
from app.modules.rag.indexing.preprocessing import (
    PREPROCESSING_VERSION,
    preprocess_page_text,
)
from app.modules.rag.indexing.tokenization import (
    TokenizerProtocol,
    encode_text,
    load_tokenizer_bundle,
)
from app.modules.rag.models import (
    SUPPORTED_EMBEDDING_MODEL,
    IndexingConfiguration,
)


class IndexingPipelineError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        total_pages: int = 0,
        extracted_pages: int = 0,
    ):
        self.code = code
        self.message = message
        self.total_pages = total_pages
        self.extracted_pages = extracted_pages
        super().__init__(message)


@dataclass(frozen=True)
class PipelineConfiguration:
    chunking_strategy: str
    chunk_size: int
    chunk_overlap: int
    embedding_model: str
    embedding_dimensions: int
    preprocessing_version: str

    @classmethod
    def from_value(
        cls,
        value: IndexingConfiguration | dict[str, Any],
    ) -> "PipelineConfiguration":
        if isinstance(value, dict):
            return cls(
                chunking_strategy=value["chunking_strategy"],
                chunk_size=int(value["chunk_size"]),
                chunk_overlap=int(value["chunk_overlap"]),
                embedding_model=value["embedding_model"],
                embedding_dimensions=int(value["embedding_dimensions"]),
                preprocessing_version=value["preprocessing_version"],
            )
        return cls(
            chunking_strategy=value.chunking_strategy,
            chunk_size=value.chunk_size,
            chunk_overlap=value.chunk_overlap,
            embedding_model=value.embedding_model,
            embedding_dimensions=value.embedding_dimensions,
            preprocessing_version=value.preprocessing_version,
        )


@dataclass(frozen=True)
class IndexingPipelineResult:
    document_version_id: Any
    organization_id: Any
    pages: list[PageText]
    chunks: list[ChunkRecord]
    total_pages: int
    extracted_pages: int
    download_duration_ms: int
    extraction_duration_ms: int
    preprocessing_duration_ms: int
    chunking_duration_ms: int
    total_duration_ms: int


def _duration_ms(start: float) -> int:
    return max(0, int((time.perf_counter() - start) * 1000))


def build_page_records(
    extracted_pages: list[ExtractedPage],
    tokenizer: TokenizerProtocol,
) -> list[PageText]:
    pages = []
    for page in extracted_pages:
        cleaned_text = preprocess_page_text(page.raw_text)
        token_ids, _ = encode_text(cleaned_text, tokenizer)
        status = (
            "EXTRACTED"
            if cleaned_text
            else page.extraction_status
            if page.extraction_status in {"IMAGE_ONLY", "FAILED"}
            else "EMPTY"
        )
        pages.append(
            PageText(
                page_number=page.page_number,
                raw_text=page.raw_text,
                cleaned_text=cleaned_text,
                character_count=len(cleaned_text),
                token_count=len(token_ids),
                extraction_status=status,
                extraction_metadata=page.extraction_metadata,
            )
        )
    return pages


async def run_indexing_pipeline(
    *,
    document_version: DocumentVersion,
    configuration: IndexingConfiguration | dict[str, Any],
    storage: SupabaseDocumentStorage,
    tokenizer: TokenizerProtocol | None = None,
    tokenizer_cache_dir: str | None = None,
    progress: Callable[..., Awaitable[None]] | None = None,
) -> IndexingPipelineResult:
    """Build extraction and chunk records for a previously authorized PDF version."""
    selected = PipelineConfiguration.from_value(configuration)
    if selected.preprocessing_version != PREPROCESSING_VERSION:
        raise IndexingPipelineError(
            "UNSUPPORTED_PREPROCESSING_VERSION",
            "The indexing configuration uses an unsupported preprocessing version.",
        )
    if selected.embedding_dimensions != 384:
        raise IndexingPipelineError(
            "UNSUPPORTED_EMBEDDING_DIMENSIONS",
            "Only 384-dimensional embeddings are supported in this phase.",
        )
    if selected.embedding_model != SUPPORTED_EMBEDDING_MODEL:
        raise IndexingPipelineError(
            "UNSUPPORTED_EMBEDDING_MODEL",
            "Only the supported all-MiniLM-L6-v2 model is available in this phase.",
        )
    if (
        selected.chunk_size <= 0
        or selected.chunk_overlap < 0
        or selected.chunk_overlap >= selected.chunk_size
        or selected.chunking_strategy not in {"FIXED_SIZE", "RECURSIVE"}
    ):
        raise IndexingPipelineError(
            "INVALID_CHUNK_CONFIGURATION",
            "The indexing configuration contains an invalid chunking strategy or size.",
        )
    try:
        bundle = load_tokenizer_bundle(
            selected.embedding_model,
            configuration.get("tokenizer_revision", "main")
            if isinstance(configuration, dict)
            else "main",
            tokenizer_cache_dir,
        )
    except (ImportError, OSError, ValueError) as exc:
        raise IndexingPipelineError(
            "TOKENIZER_UNAVAILABLE",
            "The supported embedding tokenizer could not be loaded or configured.",
        ) from exc
    configured_sequence_limit = (
        int(configuration.get("max_sequence_tokens", 256))
        if isinstance(configuration, dict)
        else 256
    )
    if selected.chunk_size > min(
        bundle.max_content_tokens,
        configured_sequence_limit - bundle.special_token_count,
    ):
        raise IndexingPipelineError(
            "INVALID_CHUNK_CONFIGURATION",
            "Chunk size exceeds the model input limit after special tokens.",
        )
    selected_tokenizer = tokenizer or bundle.tokenizer

    total_started = time.perf_counter()
    if progress:
        await progress("VALIDATING")
        await progress("DOWNLOADING")
    download_started = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory(prefix="infera-indexing-") as directory:
            pdf_path = Path(directory) / "document.pdf"
            try:
                await storage.download_to_file(
                    document_version.storage_path,
                    pdf_path,
                )
            except DocumentStorageError as exc:
                raise IndexingPipelineError(
                    "SOURCE_FILE_UNAVAILABLE",
                    "The private PDF could not be retrieved for indexing.",
                ) from exc
            download_duration_ms = _duration_ms(download_started)
            if progress:
                await progress("EXTRACTING")
            extraction_started = time.perf_counter()
            try:
                extracted = await asyncio.to_thread(extract_pdf_pages, pdf_path)
            except ExtractionError as exc:
                raise IndexingPipelineError(exc.code, exc.message) from exc
    except OSError as exc:
        raise IndexingPipelineError(
            "TEMPORARY_STORAGE_ERROR",
            "The PDF could not be staged for indexing.",
        ) from exc
    extraction_duration_ms = _duration_ms(extraction_started)

    if progress:
        await progress(
            "PREPROCESSING",
            total_pages=len(extracted),
            extracted_pages=sum(bool(page.raw_text.strip()) for page in extracted),
        )
    preprocessing_started = time.perf_counter()
    pages = await asyncio.to_thread(build_page_records, extracted, selected_tokenizer)
    preprocessing_duration_ms = _duration_ms(preprocessing_started)
    extracted_pages = sum(page.extraction_status == "EXTRACTED" for page in pages)
    if not any(page.cleaned_text.strip() for page in pages):
        raise IndexingPipelineError(
            "NO_EXTRACTABLE_TEXT",
            "No usable text could be extracted from this PDF. OCR is not supported in this phase.",
            total_pages=len(pages),
            extracted_pages=0,
        )

    if progress:
        await progress(
            "CHUNKING",
            total_pages=len(pages),
            extracted_pages=extracted_pages,
        )
    chunking_started = time.perf_counter()

    def make_chunks():
        all_chunks = []
        for page in pages:
            if not page.cleaned_text:
                continue
            all_chunks.extend(
                chunk_page(
                    text=page.cleaned_text,
                    page_number=page.page_number,
                    chunk_size=selected.chunk_size,
                    chunk_overlap=selected.chunk_overlap,
                    strategy=selected.chunking_strategy,
                    preprocessing_version=selected.preprocessing_version,
                    tokenizer=selected_tokenizer,
                    first_chunk_index=len(all_chunks),
                )
            )
        return all_chunks

    chunks = await asyncio.to_thread(make_chunks)
    chunking_duration_ms = _duration_ms(chunking_started)
    if not chunks:
        raise IndexingPipelineError(
            "NO_EXTRACTABLE_TEXT",
            "No usable text could be converted into chunks. OCR is not supported in this phase.",
            total_pages=len(pages),
            extracted_pages=extracted_pages,
        )

    return IndexingPipelineResult(
        document_version_id=document_version.id,
        organization_id=document_version.organization_id,
        pages=pages,
        chunks=chunks,
        total_pages=len(pages),
        extracted_pages=extracted_pages,
        download_duration_ms=download_duration_ms,
        extraction_duration_ms=extraction_duration_ms,
        preprocessing_duration_ms=preprocessing_duration_ms,
        chunking_duration_ms=chunking_duration_ms,
        total_duration_ms=_duration_ms(total_started),
    )
