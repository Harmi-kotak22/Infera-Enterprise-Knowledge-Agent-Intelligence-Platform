import uuid

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from pypdf import PdfWriter
from sqlalchemy.dialects import postgresql

from app.modules.documents.authorization import (
    DocumentAccess,
    authorized_documents_query,
)
from app.modules.documents.models import Document
from app.modules.documents.routes import _metadata_list
from app.modules.documents.schemas import DocumentUploadMetadata
from app.modules.documents.services import sanitize_filename, validate_pdf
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


def test_document_model_defines_tenant_and_current_version_constraints():
    assert any(
        constraint.name == "uq_documents_id_org"
        for constraint in Document.__table__.constraints
    )
    assert any(
        constraint.name == "fk_documents_current_version"
        for constraint in Document.__table__.constraints
    )
