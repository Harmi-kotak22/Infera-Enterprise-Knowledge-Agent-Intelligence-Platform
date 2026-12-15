import asyncio
import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.modules.identity import repositories
from app.modules.identity.dependencies import require_platform_admin
from app.modules.identity.invitation_services import (
    accept_invitation,
    create_invitation,
    get_valid_invitation,
)
from app.modules.identity.registration_services import approve_registration_request
from app.modules.identity.routes.auth import auth_status
from app.modules.identity.routes.invitations import _created_response
from app.modules.identity.schemas import (
    OrganizationInvitationCreate,
    OrganizationRegistrationCreate,
)
from app.modules.identity.services import verified_email_from_access_token


def _settings() -> Settings:
    return Settings(
        DATABASE_URL="postgresql+psycopg://user:pass@localhost/infera",
        FRONTEND_BASE_URL="https://app.example.test/",
        ORGANIZATION_INVITATION_EXPIRATION_HOURS=72,
    )


def test_registration_domain_is_normalized_and_validated():
    request = OrganizationRegistrationCreate(
        organization_name="Example",
        organization_domain="WWW.Example.COM.",
    )

    assert request.organization_domain == "www.example.com"
    with pytest.raises(ValueError):
        OrganizationRegistrationCreate(
            organization_name="Example",
            organization_domain="https://example.com",
        )


def test_platform_admin_dependency_uses_database_authority(monkeypatch):
    user = SimpleNamespace(id=uuid.uuid4())
    monkeypatch.setattr(repositories, "get_platform_admin", Mock(return_value=None))

    with pytest.raises(HTTPException) as error:
        require_platform_admin(user, Mock())

    assert error.value.status_code == 403


def test_verified_email_comes_from_supabase_user_endpoint(monkeypatch):
    user_id = uuid.uuid4()

    class MockClient:
        def __init__(self, **_):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def get(self, url, headers):
            assert url == "https://example.supabase.co/auth/v1/user"
            assert headers["Authorization"] == "Bearer access-token"
            return SimpleNamespace(
                status_code=200,
                is_success=True,
                json=lambda: {
                    "id": str(user_id),
                    "email": "User@Example.com",
                    "email_confirmed_at": "2026-01-01T00:00:00Z",
                },
            )

    settings = Settings(
        DATABASE_URL="postgresql+psycopg://user:pass@localhost/infera",
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY="public-anon-key",
    )
    monkeypatch.setattr("app.modules.identity.services.httpx.AsyncClient", MockClient)

    email = asyncio.run(
        verified_email_from_access_token(settings, user_id, "access-token")
    )

    assert email == "user@example.com"


def test_auth_status_reports_supabase_confirmation_state(monkeypatch):
    user_id = uuid.uuid4()
    user = SimpleNamespace(id=user_id, access_token="access-token")
    settings = _settings()

    async def get_auth_user(*_):
        return {"id": str(user_id), "email": "user@example.com"}

    monkeypatch.setattr(
        "app.modules.identity.routes.auth.supabase_user_from_access_token",
        get_auth_user,
    )

    result = asyncio.run(auth_status(user, settings))

    assert result.email_verified is False


def test_approval_creates_org_and_marks_request_in_same_commit(monkeypatch):
    request_id = uuid.uuid4()
    applicant_id = uuid.uuid4()
    admin_id = uuid.uuid4()
    organization_id = uuid.uuid4()
    registration = SimpleNamespace(
        id=request_id,
        requested_by=applicant_id,
        organization_name="Example Organization",
        organization_domain="example.com",
        status="PENDING",
        reviewed_by=None,
        reviewed_at=None,
        approved_organization_id=None,
    )
    db = Mock()
    create_org = Mock(return_value=SimpleNamespace(id=organization_id))
    monkeypatch.setattr(
        repositories, "lock_registration_request", Mock(return_value=registration)
    )
    monkeypatch.setattr(
        "app.modules.identity.registration_services.create_organization_in_transaction",
        create_org,
    )

    result = approve_registration_request(db, request_id, admin_id, None)

    create_org.assert_called_once_with(
        db, applicant_id, "Example Organization", "example-organization"
    )
    assert result.status == "APPROVED"
    assert result.reviewed_by == admin_id
    assert result.approved_organization_id == organization_id
    db.commit.assert_called_once()


def test_invitation_persists_only_a_hash_and_returns_a_one_time_link(monkeypatch):
    organization_id = uuid.uuid4()
    inviter_id = uuid.uuid4()
    organization = SimpleNamespace(id=organization_id)
    monkeypatch.setattr(repositories, "lock_organization", Mock(return_value=True))
    monkeypatch.setattr(
        repositories, "get_organization", Mock(return_value=organization)
    )
    monkeypatch.setattr(
        repositories,
        "get_active_membership",
        Mock(return_value=SimpleNamespace(role="ADMIN")),
    )
    monkeypatch.setattr(repositories, "expire_pending_invitations_for_email", Mock())
    monkeypatch.setattr(
        repositories, "get_membership_by_email", Mock(return_value=None)
    )
    monkeypatch.setattr(
        repositories, "get_pending_invitation_by_email", Mock(return_value=None)
    )
    db = Mock()

    invitation, invitation_url = create_invitation(
        db,
        _settings(),
        organization_id,
        inviter_id,
        OrganizationInvitationCreate(email="Employee@Example.com"),
    )

    token = parse_qs(urlparse(invitation_url).query)["token"][0]
    assert invitation.email == "employee@example.com"
    assert invitation.role == "MEMBER"
    assert invitation.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert token not in invitation.token_hash
    assert invitation_url.startswith("https://app.example.test/accept-invitation?")
    assert invitation.expires_at - datetime.now(UTC) <= timedelta(hours=72)
    db.commit.assert_called_once()


def test_created_invitation_response_includes_generated_link():
    now = datetime.now(UTC)
    invitation = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        email="member@example.com",
        role="MEMBER",
        invited_by=uuid.uuid4(),
        status="PENDING",
        expires_at=now + timedelta(hours=1),
        accepted_at=None,
        accepted_by=None,
        created_at=now,
        updated_at=now,
    )
    invitation_url = "https://app.example.test/accept-invitation?token=one-time"

    response = _created_response(invitation, invitation_url)

    assert response.invitation_url == invitation_url
    assert response.status == "PENDING"


def test_invitation_acceptance_uses_invited_role_and_verified_email(monkeypatch):
    organization_id = uuid.uuid4()
    inviter_id = uuid.uuid4()
    member_id = uuid.uuid4()
    token = "random-invitation-token-that-is-long-enough"
    invitation = SimpleNamespace(
        organization_id=organization_id,
        status="PENDING",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        email="member@example.com",
        invited_by=inviter_id,
        role="ADMIN",
        accepted_at=None,
        accepted_by=None,
    )
    organization = SimpleNamespace(id=organization_id, name="Example")
    monkeypatch.setattr(
        repositories, "get_invitation_by_hash", Mock(return_value=invitation)
    )
    monkeypatch.setattr(repositories, "lock_organization", Mock(return_value=True))
    monkeypatch.setattr(
        repositories, "get_organization", Mock(return_value=organization)
    )
    monkeypatch.setattr(
        repositories,
        "get_active_membership",
        Mock(return_value=SimpleNamespace(role="ADMIN")),
    )
    monkeypatch.setattr(
        repositories, "get_membership_for_profile", Mock(return_value=None)
    )
    ensure_profile = Mock()
    monkeypatch.setattr(repositories, "ensure_profile", ensure_profile)
    db = Mock()

    membership, result_organization = accept_invitation(
        db, token, member_id, "Member", "MEMBER@example.com"
    )

    assert membership.profile_id == member_id
    assert membership.role == "ADMIN"
    assert invitation.status == "ACCEPTED"
    assert invitation.accepted_by == member_id
    assert result_organization is organization
    ensure_profile.assert_called_once_with(
        db, member_id, "Member", "member@example.com"
    )
    db.commit.assert_called_once()


def test_invitation_acceptance_rejects_email_mismatch_without_commit(monkeypatch):
    invitation = SimpleNamespace(
        organization_id=uuid.uuid4(),
        status="PENDING",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        email="member@example.com",
        invited_by=uuid.uuid4(),
        role="MEMBER",
    )
    monkeypatch.setattr(
        repositories, "get_invitation_by_hash", Mock(return_value=invitation)
    )
    monkeypatch.setattr(repositories, "lock_organization", Mock(return_value=True))
    db = Mock()

    with pytest.raises(HTTPException) as error:
        accept_invitation(
            db,
            "random-invitation-token-that-is-long-enough",
            uuid.uuid4(),
            "User",
            "other@example.com",
        )

    assert error.value.status_code == 403
    db.commit.assert_not_called()


def test_expired_invitation_is_invalid_even_when_still_pending(monkeypatch):
    invitation = SimpleNamespace(
        organization_id=uuid.uuid4(),
        status="PENDING",
        expires_at=datetime.now(UTC) - timedelta(seconds=1),
    )
    monkeypatch.setattr(
        repositories, "get_invitation_by_hash", Mock(return_value=invitation)
    )

    with pytest.raises(HTTPException) as error:
        get_valid_invitation(Mock(), "random-invitation-token-that-is-long-enough")

    assert error.value.status_code == 410
