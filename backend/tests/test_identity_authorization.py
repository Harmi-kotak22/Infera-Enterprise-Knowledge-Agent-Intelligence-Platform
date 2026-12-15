import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.core.config import Settings
from app.modules.identity import dependencies, repositories
from app.modules.identity.dependencies import AuthenticatedUser
from app.modules.identity.schemas import MembershipUpdate
from app.modules.identity.services import update_member
from scripts.provision_platform_admin import display_name_for_auth_user


@pytest.mark.parametrize(
    "change",
    [
        {"role": "MEMBER"},
        {"is_active": False},
    ],
)
def test_last_active_administrator_cannot_be_removed(monkeypatch, change):
    organization_id = uuid.uuid4()
    membership_id = uuid.uuid4()
    membership = SimpleNamespace(role="ADMIN", is_active=True)
    db = Mock()
    monkeypatch.setattr(repositories, "lock_organization", Mock())
    monkeypatch.setattr(repositories, "get_membership", Mock(return_value=membership))
    monkeypatch.setattr(
        repositories, "count_active_administrators", Mock(return_value=1)
    )

    with pytest.raises(HTTPException) as error:
        update_member(
            db,
            organization_id,
            membership_id,
            MembershipUpdate(**change),
        )

    assert error.value.status_code == 409
    db.commit.assert_not_called()


def test_active_membership_dependency_rejects_nonmembers(monkeypatch):
    organization_id = uuid.uuid4()
    user = AuthenticatedUser(uuid.uuid4(), {})
    monkeypatch.setattr(repositories, "get_active_membership", Mock(return_value=None))

    with pytest.raises(HTTPException) as error:
        dependencies.get_active_membership(organization_id, user, Mock())

    assert error.value.status_code == 403


def test_member_role_cannot_pass_admin_dependency():
    with pytest.raises(HTTPException) as error:
        dependencies.require_admin(SimpleNamespace(role="MEMBER"))

    assert error.value.status_code == 403


def test_current_user_accepts_valid_supabase_hs256_access_token():
    user_id = uuid.uuid4()
    secret = "test-signing-secret"
    settings = Settings(
        DATABASE_URL="postgresql+psycopg://user:pass@localhost/infera",
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_JWT_SECRET=secret,
    )
    token = jwt.encode(
        {
            "sub": str(user_id),
            "iss": "https://example.supabase.co/auth/v1",
            "aud": "authenticated",
            "role": "authenticated",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        secret,
        algorithm="HS256",
    )

    user = dependencies.get_current_user(
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=token),
        settings,
    )

    assert user.id == user_id


def test_verified_user_dependency_rejects_unconfirmed_email(monkeypatch):
    user = AuthenticatedUser(uuid.uuid4(), {}, "access-token")

    async def reject_unverified(*_args):
        raise HTTPException(
            status_code=403,
            detail="Verify your email address before continuing",
        )

    monkeypatch.setattr(
        dependencies, "verified_email_from_access_token", reject_unverified
    )
    settings = Settings(
        DATABASE_URL="postgresql+psycopg://user:pass@localhost/infera",
        SUPABASE_URL="https://example.supabase.co",
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(dependencies.require_verified_user(user, settings))

    assert error.value.status_code == 403


def test_platform_admin_profile_name_uses_auth_metadata_or_email():
    assert (
        display_name_for_auth_user(
            {"user_metadata": {"display_name": "Platform Operator"}},
            "operator@example.com",
        )
        == "Platform Operator"
    )
    assert (
        display_name_for_auth_user({}, "operator@example.com") == "operator"
    )
