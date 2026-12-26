import re
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import postgresql

from app.core.config import Settings
from app.modules.documents.authorization import DocumentAccess
from app.modules.rag.models import IndexingConfiguration
from app.modules.rag.retrieval import query
from app.modules.rag.retrieval.repositories import build_retrieval_statement
from app.modules.rag.retrieval.schemas import (
    RetrievalMetadataFilters,
    SemanticRetrievalRequest,
)


class WhitespaceTokenizer:
    model_max_length = 512

    def __call__(
        self,
        text: str,
        *,
        add_special_tokens: bool,
        return_offsets_mapping: bool,
        truncation: bool,
    ) -> dict[str, list]:
        matches = list(re.finditer(r"\S+", text))
        return {
            "input_ids": list(range(len(matches))),
            "offset_mapping": [(match.start(), match.end()) for match in matches],
        }

    def num_special_tokens_to_add(self, pair: bool = False) -> int:
        return 2


def _settings() -> Settings:
    return Settings(DATABASE_URL="postgresql+psycopg://user:pass@localhost/infera")


def _access(role: str = "MEMBER") -> DocumentAccess:
    organization_id = uuid.uuid4()
    membership = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=organization_id,
        profile_id=uuid.uuid4(),
        role=role,
        is_active=True,
    )
    return DocumentAccess(
        organization_id=organization_id,
        profile_id=membership.profile_id,
        membership=membership,
    )


def _configuration(access: DocumentAccess) -> IndexingConfiguration:
    return IndexingConfiguration(
        id=uuid.uuid4(),
        organization_id=access.organization_id,
        name="Default",
        chunking_strategy="FIXED_SIZE",
        chunk_size=200,
        chunk_overlap=40,
        embedding_model="sentence-transformers/all-MiniLM-L6-v2",
        embedding_dimensions=384,
        preprocessing_version="infera-clean-v1",
        is_default=True,
    )


def test_query_normalization_preserves_identifiers_and_numbers() -> None:
    assert query.normalize_query(
        "  e\u0301 ID-ABC_42\r\nAmount: 1,200.50\x00\t  "
    ) == "é ID-ABC_42\nAmount: 1,200.50"


def test_query_embedding_counts_special_tokens_and_normalizes(monkeypatch) -> None:
    tokenizer = WhitespaceTokenizer()
    monkeypatch.setattr(
        query,
        "load_tokenizer_bundle",
        lambda *args: SimpleNamespace(
            tokenizer=tokenizer,
            max_sequence_length=256,
            special_token_count=2,
        ),
    )
    monkeypatch.setattr(query, "encode_text", lambda text, selected: (
        list(selected(text, add_special_tokens=False, return_offsets_mapping=True, truncation=False)["input_ids"]),
        [],
    ))
    monkeypatch.setattr(
        query,
        "generate_embeddings",
        lambda *args, **kwargs: [[1.0] + [0.0] * 383],
    )

    result = query.embed_query(
        "  e\u0301 ID-42  ",
        _settings(),
        model_name="sentence-transformers/all-MiniLM-L6-v2",
        model_revision="model-revision",
        tokenizer_revision="tokenizer-revision",
        max_sequence_tokens=256,
    )

    assert result.normalized_query == "é ID-42"
    assert result.token_count == 2
    assert result.input_token_count == 4
    assert len(result.vector) == 384


def test_oversized_tokenized_query_is_rejected_before_embedding(monkeypatch) -> None:
    tokenizer = WhitespaceTokenizer()
    monkeypatch.setattr(
        query,
        "load_tokenizer_bundle",
        lambda *args: SimpleNamespace(
            tokenizer=tokenizer,
            max_sequence_length=256,
            special_token_count=2,
        ),
    )
    monkeypatch.setattr(query, "encode_text", lambda text, selected: (
        list(range(3)),
        [],
    ))
    monkeypatch.setattr(
        query,
        "generate_embeddings",
        lambda *args, **kwargs: pytest.fail("Embedding should not run"),
    )

    with pytest.raises(query.RetrievalError, match="including special tokens"):
        query.embed_query(
            "too many tokens",
            _settings(),
            model_name="sentence-transformers/all-MiniLM-L6-v2",
            model_revision="model-revision",
            tokenizer_revision="tokenizer-revision",
            max_sequence_tokens=4,
        )


def test_retrieval_request_validates_threshold_and_unique_documents() -> None:
    with pytest.raises(ValueError, match="searchable"):
        SemanticRetrievalRequest(query="   ")

    with pytest.raises(ValueError):
        SemanticRetrievalRequest(query="query", minimum_similarity=1.1)

    document_id = uuid.uuid4()
    with pytest.raises(ValueError, match="unique"):
        SemanticRetrievalRequest(
            query="annual report",
            document_ids=[document_id, document_id],
        )


def test_retrieval_statement_scopes_documents_and_uses_cosine_distance() -> None:
    access = _access()
    configuration = _configuration(access)
    statement = build_retrieval_statement(
        access,
        configuration,
        _settings(),
        [1.0] + [0.0] * 383,
        top_k=5,
        minimum_similarity=0.25,
        document_ids=None,
        metadata_filters=RetrievalMetadataFilters(
            document_category="Research",
            document_tags=["internal"],
        ),
    )
    compiled = statement.compile(dialect=postgresql.dialect())
    sql = str(compiled)

    assert " <=> " in sql
    assert "current_version_id" in sql
    assert "lifecycle_status" in sql
    assert "document_permissions" in sql
    assert "retrieval_eligible_runs" in sql
    assert "row_number()" in sql
    assert "@>" in sql
