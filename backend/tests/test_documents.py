import uuid
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from pypdf import PdfWriter
from sqlalchemy.dialects import postgresql

from app.core.config import Settings
from app.modules.documents.authorization import (
    DocumentAccess,
    authorized_documents_query,
)
from app.modules.documents.models import Document
from app.modules.documents.repositories import document_rows_statement
from app.modules.documents.routes import _content_disposition, _metadata_list
from app.modules.documents.schemas import (
    DocumentMetadataUpdate,
    DocumentUploadMetadata,
    DocumentVersionRead,
)
from app.modules.documents.services import sanitize_filename, validate_pdf
from app.modules.documents.storage import (
    DocumentStorageError,
    SupabaseDocumentStorage,
)
from app.modules.identity.models import Membership


def _pdf(path, *, password=None):
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    if password:
        writer.encrypt(password)
    with path.open("wb") as target:
        writer.write(target)


def _access(role):
    organization_id = uuid.uuid4()
    return DocumentAccess(
        organization_id=organization_id,
        profile_id=uuid.uuid4(),
        membership=Membership(
            id=uuid.uuid4(),
            organization_id=organization_id,
            profile_id=uuid.uuid4(),
            role=role,
            is_active=True,
        ),
    )


def test_pdf_validation_accepts_readable_pdf_and_rejects_encrypted(tmp_path):
    valid_pdf = tmp_path / "valid.pdf"
    encrypted_pdf = tmp_path / "encrypted.pdf"
    _pdf(valid_pdf)
    _pdf(encrypted_pdf, password="secret")

    assert validate_pdf(valid_pdf, "valid.pdf", "application/pdf") == 1
    with pytest.raises(HTTPException, match="Password-protected"):
        validate_pdf(encrypted_pdf, "encrypted.pdf", "application/pdf")


def test_pdf_validation_rejects_bad_signature_and_non_pdf_extension(tmp_path):
    invalid_pdf = tmp_path / "invalid.pdf"
    invalid_pdf.write_bytes(b"not a pdf")

    with pytest.raises(HTTPException, match="signature"):
        validate_pdf(invalid_pdf, "invalid.pdf", "application/pdf")
    with pytest.raises(HTTPException, match="Only PDF"):
        validate_pdf(invalid_pdf, "invalid.txt", "application/pdf")


def test_upload_metadata_normalizes_text_and_unique_tags():
    metadata = DocumentUploadMetadata.model_validate(
        {
            "title": "  Annual report  ",
            "tags": ["Finance", "finance", " Q4 "],
            "visibility": "RESTRICTED",
        }
    )

    assert metadata.title == "Annual report"
    assert metadata.tags == ["Finance", "Q4"]
    with pytest.raises(ValidationError, match="Title cannot be blank"):
        DocumentUploadMetadata(title="   ")


def test_batch_metadata_requires_one_entry_per_file():
    assert _metadata_list('{"title":"Report"}', 1) == [{"title": "Report"}]
    with pytest.raises(HTTPException, match="same order"):
        _metadata_list("[]", 1)


def test_filename_sanitization_uses_basename_and_removes_controls():
    assert sanitize_filename("..\\private\\report\\x\x00.pdf") == "x.pdf"


def test_document_query_filters_tenant_lifecycle_and_member_visibility():
    access = _access("MEMBER")
    sql = str(
        authorized_documents_query(access).compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )

    assert str(access.organization_id) in sql
    assert "DELETION_PENDING" in sql
    assert "ACTIVE" in sql
    assert "ORGANIZATION" in sql
    assert "document_permissions" in sql


def test_document_admin_query_remains_organization_scoped():
    access = _access("ADMIN")
    sql = str(
        authorized_documents_query(access).compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )

    assert str(access.organization_id) in sql
    assert "DELETION_PENDING" in sql
    assert "document_permissions" not in sql


def test_document_library_defaults_to_active_for_admins():
    access = _access("ADMIN")
    statement, _, _ = document_rows_statement(access)
    sql = str(
        statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )

    assert "ACTIVE" in sql
    assert "DELETION_PENDING" in sql


def test_metadata_patch_reuses_upload_validation_and_forbids_visibility():
    patch = DocumentMetadataUpdate(
        title="  Quarterly report ",
        tags=["Finance", "finance", " Q4 "],
    )

    assert patch.model_dump(exclude_unset=True) == {
        "title": "Quarterly report",
        "tags": ["Finance", "Q4"],
    }
    with pytest.raises(ValidationError):
        DocumentMetadataUpdate.model_validate({"visibility": "RESTRICTED"})
    with pytest.raises(ValidationError):
        DocumentMetadataUpdate.model_validate({"title": None})


def test_version_read_has_current_indicator_and_upload_metadata():
    uploaded_at = datetime.now(UTC)
    version = DocumentVersionRead(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        version_number=2,
        is_current=False,
        original_filename="report.pdf",
        file_size_bytes=100,
        page_count=3,
        processing_status="PENDING",
        uploaded_by=uuid.uuid4(),
        uploader_name="Admin",
        created_at=uploaded_at,
        uploaded_at=uploaded_at,
        change_notes="Updated figures",
    )

    assert version.version_number == 2
    assert version.is_current is False
    assert version.processing_status == "PENDING"


def test_pdf_response_disposition_is_safe_and_encodes_unicode():
    header = _content_disposition("inline", sanitize_filename("résumé.pdf"))

    assert header.startswith('inline; filename="r_sum_.pdf"')
    assert "filename*=UTF-8''r%C3%A9sum%C3%A9.pdf" in header


@pytest.mark.anyio
async def test_storage_stream_forwards_range_with_server_credentials(monkeypatch):
    seen = {}

    class FakeResponse:
        status_code = 206

        def __init__(self):
            self.headers = {"Content-Range": "bytes 0-3/4", "Content-Length": "4"}

        async def aclose(self):
            return None

    class FakeClient:
        def __init__(self, timeout):
            pass

        def build_request(self, method, url, headers):
            seen["method"] = method
            seen["url"] = url
            seen["headers"] = headers
            return object()

        async def send(self, request, stream):
            seen["stream"] = stream
            return FakeResponse()

        async def aclose(self):
            return None

    monkeypatch.setattr(
        "app.modules.documents.storage.httpx.AsyncClient", FakeClient
    )
    storage = SupabaseDocumentStorage(
        Settings(
            DATABASE_URL="postgresql://test:test@localhost/test",
            SUPABASE_URL="https://example.supabase.co",
            SUPABASE_SERVICE_ROLE_KEY="test-service-key",
        )
    )

    stream = await storage.open_download(
        "organizations/org/documents/doc/versions/version.pdf",
        "bytes=0-3",
    )

    assert stream.response.status_code == 206
    assert seen["headers"]["Range"] == "bytes=0-3"
    assert seen["headers"]["Authorization"] == "Bearer test-service-key"
    await stream.close()


@pytest.mark.anyio
async def test_storage_delete_treats_missing_object_as_idempotent(monkeypatch):
    class FakeResponse:
        status_code = 404
        is_success = False

        def json(self):
            return {"error": "Object not found"}

    class FakeClient:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def delete(self, url, headers):
            return FakeResponse()

    monkeypatch.setattr(
        "app.modules.documents.storage.httpx.AsyncClient", FakeClient
    )
    storage = SupabaseDocumentStorage(
        Settings(
            DATABASE_URL="postgresql://test:test@localhost/test",
            SUPABASE_URL="https://example.supabase.co",
            SUPABASE_SERVICE_ROLE_KEY="test-service-key",
        )
    )

    await storage.delete("organizations/org/documents/doc/versions/version.pdf")


@pytest.mark.anyio
async def test_storage_delete_does_not_hide_missing_bucket(monkeypatch):
    class FakeResponse:
        status_code = 404
        is_success = False

        def json(self):
            return {"error": "Bucket not found"}

    class FakeClient:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def delete(self, url, headers):
            return FakeResponse()

    monkeypatch.setattr(
        "app.modules.documents.storage.httpx.AsyncClient", FakeClient
    )
    storage = SupabaseDocumentStorage(
        Settings(
            DATABASE_URL="postgresql://test:test@localhost/test",
            SUPABASE_URL="https://example.supabase.co",
            SUPABASE_SERVICE_ROLE_KEY="test-service-key",
        )
    )

    with pytest.raises(DocumentStorageError):
        await storage.delete("organizations/org/documents/doc/versions/version.pdf")


def test_document_model_defines_tenant_and_current_version_constraints():
    assert any(
        constraint.name == "uq_documents_id_org"
        for constraint in Document.__table__.constraints
    )
    assert any(
        constraint.name == "fk_documents_current_version"
        for constraint in Document.__table__.constraints
    )
