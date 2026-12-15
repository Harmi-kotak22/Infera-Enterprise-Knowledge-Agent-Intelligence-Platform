import asyncio
import re
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.config import Settings
from app.modules.rag.indexing import embeddings
from app.modules.rag.indexing.embeddings import EmbeddingError, generate_embeddings
from app.modules.rag.indexing.jobs import configuration_snapshot
from app.modules.rag.indexing.pipeline import run_indexing_pipeline
from app.modules.rag.indexing.run_routes import _detail
from app.modules.rag.indexing.run_schemas import IndexingBatchCreate
from app.modules.rag.indexing.tokenization import TokenizerBundle
from app.modules.rag.models import IndexingConfiguration, IndexingJob, IndexingRun


class FakeTokenizer:
    model_max_length = 512

    def __call__(
        self,
        text: str,
        *,
        add_special_tokens: bool,
        return_offsets_mapping: bool,
        truncation: bool,
    ) -> dict[str, list]:
        tokens = list(re.finditer(r"\S+", text))
        return {
            "input_ids": list(range(len(tokens))),
            "offset_mapping": [(token.start(), token.end()) for token in tokens],
        }

    def num_special_tokens_to_add(self, pair: bool = False) -> int:
        return 2


class FakeModel:
    def __init__(self, vector_count: int = 1):
        self.vector_count = vector_count

    def encode(self, texts, **kwargs):
        return [
            [1.0] + [0.0] * 383
            for _ in range(min(len(texts), self.vector_count))
        ]


def _settings(tmp_path) -> Settings:
    return Settings(
        DATABASE_URL="postgresql+psycopg://test:test@localhost/infera",
        INDEXING_MODEL_CACHE_DIR=tmp_path,
    )


def test_embeddings_are_normalized_and_correspond_one_to_one(
    monkeypatch, tmp_path
) -> None:
    bundle = TokenizerBundle(
        tokenizer=FakeTokenizer(),
        max_sequence_length=512,
        special_token_count=2,
    )
    monkeypatch.setattr(embeddings, "load_tokenizer_bundle", lambda *args: bundle)
    monkeypatch.setattr(
        embeddings,
        "_load_model",
        lambda *args: FakeModel(vector_count=2),
    )

    vectors = generate_embeddings(["first text", "second text"], _settings(tmp_path))

    assert len(vectors) == 2
    assert all(len(vector) == 384 for vector in vectors)
    assert vectors[0][0] == 1.0


def test_embedding_input_limit_includes_special_tokens(monkeypatch, tmp_path) -> None:
    bundle = TokenizerBundle(
        tokenizer=FakeTokenizer(),
        max_sequence_length=512,
        special_token_count=2,
    )
    monkeypatch.setattr(embeddings, "load_tokenizer_bundle", lambda *args: bundle)
    monkeypatch.setattr(
        embeddings,
        "_load_model",
        lambda *args: pytest.fail("model should not load for oversized input"),
    )

    with pytest.raises(EmbeddingError, match="256-token"):
        generate_embeddings(["word " * 255], _settings(tmp_path))


def test_embedding_count_mismatch_is_rejected(monkeypatch, tmp_path) -> None:
    bundle = TokenizerBundle(
        tokenizer=FakeTokenizer(),
        max_sequence_length=512,
        special_token_count=2,
    )
    monkeypatch.setattr(embeddings, "load_tokenizer_bundle", lambda *args: bundle)
    monkeypatch.setattr(embeddings, "_load_model", lambda *args: FakeModel(0))

    with pytest.raises(EmbeddingError, match="unexpected number"):
        generate_embeddings(["one", "two"], _settings(tmp_path))


def test_configuration_snapshot_captures_revisions_and_limits(tmp_path) -> None:
    settings = _settings(tmp_path).model_copy(
        update={
            "INDEXING_MODEL_REVISION": "model-commit",
            "INDEXING_TOKENIZER_REVISION": "tokenizer-commit",
        }
    )
    config = IndexingConfiguration(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        name="Default",
        chunking_strategy="FIXED_SIZE",
        chunk_size=200,
        chunk_overlap=40,
        embedding_model="sentence-transformers/all-MiniLM-L6-v2",
        embedding_dimensions=384,
        preprocessing_version="infera-clean-v1",
        is_default=True,
        created_by=uuid.uuid4(),
    )

    snapshot = configuration_snapshot(config, settings)

    assert snapshot["model_revision"] == "model-commit"
    assert snapshot["tokenizer_revision"] == "tokenizer-commit"
    assert snapshot["max_sequence_tokens"] == 256


def test_batch_request_rejects_duplicate_versions() -> None:
    version_id = uuid.uuid4()

    with pytest.raises(ValueError, match="must be unique"):
        IndexingBatchCreate(document_version_ids=[version_id, version_id])


def test_indexing_run_detail_serializes_job_status() -> None:
    now = datetime.now(UTC)
    organization_id = uuid.uuid4()
    run = IndexingRun(
        id=uuid.uuid4(),
        organization_id=organization_id,
        document_version_id=uuid.uuid4(),
        configuration_id=uuid.uuid4(),
        configuration_snapshot={},
        status="PROCESSING",
        total_pages=0,
        extracted_pages=0,
        total_chunks=0,
        total_tokens=0,
        total_embeddings=0,
        requested_by=uuid.uuid4(),
        created_at=now,
    )
    job = IndexingJob(
        id=uuid.uuid4(),
        organization_id=organization_id,
        indexing_run_id=run.id,
        status="RUNNING",
        attempt_count=1,
        max_attempts=3,
        available_at=now,
        updated_at=now,
    )

    response = _detail(run, job)

    assert response.id == run.id
    assert response.job.status == "RUNNING"
    assert response.job.attempt_count == 1


def test_pipeline_extracts_and_chunks_pdf_without_external_storage(tmp_path) -> None:
    import pymupdf

    pdf_path = tmp_path / "source.pdf"
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "A local indexing pipeline test paragraph.")
    pdf.save(pdf_path)
    pdf.close()

    class LocalStorage:
        async def download_to_file(self, storage_path: str, target: Path) -> int:
            shutil.copyfile(pdf_path, target)
            return target.stat().st_size

    tokenizer = embeddings.load_tokenizer_bundle().tokenizer
    version = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        storage_path="test/source.pdf",
    )
    configuration = {
        "chunking_strategy": "FIXED_SIZE",
        "chunk_size": 200,
        "chunk_overlap": 40,
        "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
        "embedding_dimensions": 384,
        "preprocessing_version": "infera-clean-v1",
        "tokenizer_revision": "main",
        "max_sequence_tokens": 256,
    }

    result = asyncio.run(
        run_indexing_pipeline(
            document_version=version,
            configuration=configuration,
            storage=LocalStorage(),
            tokenizer=tokenizer,
        )
    )

    assert result.total_pages == result.extracted_pages == 1
    assert result.pages[0].cleaned_text == "A local indexing pipeline test paragraph."
    assert result.chunks[0].source_spans[0]["page_number"] == 1
    assert result.download_duration_ms >= 0
