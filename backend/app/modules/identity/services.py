import uuid
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.identity import repositories
from app.modules.identity.models import Membership, Organization, Profile
from app.modules.identity.schemas import (
    LoginRequest,
    MembershipCreate,
    MembershipUpdate,
    OrganizationCreate,
    OrganizationUpdate,
    RegisterRequest,
)
from app.modules.rag.models import (
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    PREPROCESSING_VERSION,
    SUPPORTED_EMBEDDING_DIMENSIONS,
    SUPPORTED_EMBEDDING_MODEL,
    IndexingConfiguration,
)


def _supabase_auth_url(settings: Settings, endpoint: str) -> str:
    if not settings.SUPABASE_URL or not settings.SUPABASE_ANON_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Auth is not configured",
        )
    return f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/{endpoint}"


async def _auth_request(
    settings: Settings, endpoint: str, payload: dict[str, Any]
) -> dict[str, Any]:
    url = _supabase_auth_url(settings, endpoint)
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                url,
                json=payload,
                headers={"apikey": settings.SUPABASE_ANON_KEY or ""},
            )
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase Auth is unavailable",
        ) from exc

    try:
        body = response.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase Auth returned an invalid response",
        ) from exc

    if not isinstance(body, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase Auth returned an invalid response",
        )

    if not response.is_success:
        if 400 <= response.status_code < 500:
            detail = body.get("msg") or body.get("message") or "Authentication failed"
            raise HTTPException(status_code=response.status_code, detail=detail)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase Auth is unavailable",
        )

    return body


async def supabase_user_from_access_token(
    settings: Settings, user_id: uuid.UUID, access_token: str | None
) -> dict[str, Any]:
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    url = _supabase_auth_url(settings, "user")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                url,
                headers={
                    "apikey": settings.SUPABASE_ANON_KEY or "",
                    "Authorization": f"Bearer {access_token}",
                },
            )
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase Auth is unavailable",
        ) from exc

    if response.status_code in {401, 403}:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
        )
    if not response.is_success:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not verify the authenticated email address",
        )
    try:
        body = response.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase Auth returned an invalid response",
        ) from exc

    if (
        not isinstance(body, dict)
        or str(body.get("id")) != str(user_id)
        or not body.get("email")
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Supabase Auth returned an invalid user",
        )
    return body


async def verified_email_from_access_token(
    settings: Settings, user_id: uuid.UUID, access_token: str | None
) -> str:
    body = await supabase_user_from_access_token(settings, user_id, access_token)
    if not body.get("email_confirmed_at") and not body.get("confirmed_at"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Verify your email address before continuing",
        )
    return str(body["email"]).strip().casefold()


async def register_user(
    db: Session, settings: Settings, request: RegisterRequest
) -> dict[str, Any]:
    response = await _auth_request(
        settings,
        "signup",
        {
            "email": str(request.email),
            "password": request.password,
            "data": {"display_name": request.display_name},
        },
    )
    auth_user = response.get("user")
    if not isinstance(auth_user, dict) or not auth_user.get("id"):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase Auth returned an invalid user",
        )
    try:
        profile_id = uuid.UUID(str(auth_user["id"]))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase Auth returned an invalid user",
        ) from exc

    auth_email = auth_user.get("email")
    repositories.ensure_profile(
        db,
        profile_id,
        request.display_name,
        auth_email if isinstance(auth_email, str) else None,
    )
    db.commit()
    return response


async def login_user(settings: Settings, request: LoginRequest) -> dict[str, Any]:
    return await _auth_request(
        settings,
        "token?grant_type=password",
        {"email": str(request.email), "password": request.password},
    )


def get_or_create_profile(
    db: Session,
    profile_id: uuid.UUID,
    display_name: str,
    email: str | None = None,
) -> Profile:
    profile = repositories.ensure_profile(db, profile_id, display_name, email)
    db.commit()
    return profile


def update_profile(
    db: Session,
    profile_id: uuid.UUID,
    display_name: str,
    email: str | None = None,
) -> Profile:
    profile = repositories.upsert_profile(db, profile_id, display_name, email)
    db.commit()
    db.refresh(profile)
    return profile


def create_organization(
    db: Session,
    profile_id: uuid.UUID,
    display_name: str,
    request: OrganizationCreate,
) -> Organization:
    repositories.ensure_profile(db, profile_id, display_name)
    try:
        organization = create_organization_in_transaction(
            db, profile_id, request.name, request.slug
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if (
            getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            != "uq_organizations_slug"
        ):
            raise
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An organization with this slug already exists",
        ) from exc
    db.refresh(organization)
    return organization


def create_organization_in_transaction(
    db: Session, profile_id: uuid.UUID, name: str, slug: str
) -> Organization:
    organization = Organization(name=name, slug=slug)
    db.add(organization)
    db.flush()
    db.add(
        Membership(
            organization_id=organization.id,
            profile_id=profile_id,
            role="ADMIN",
            is_active=True,
        )
    )
    db.add(
        IndexingConfiguration(
            organization_id=organization.id,
            name="Default",
            chunking_strategy="FIXED_SIZE",
            chunk_size=DEFAULT_CHUNK_SIZE,
            chunk_overlap=DEFAULT_CHUNK_OVERLAP,
            embedding_model=SUPPORTED_EMBEDDING_MODEL,
            embedding_dimensions=SUPPORTED_EMBEDDING_DIMENSIONS,
            preprocessing_version=PREPROCESSING_VERSION,
            is_default=True,
            created_by=profile_id,
        )
    )
    db.flush()
    return organization


def update_organization(
    db: Session, organization: Organization, request: OrganizationUpdate
) -> Organization:
    if request.name is not None:
        organization.name = request.name
    if request.slug is not None:
        organization.slug = request.slug
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if (
            getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            != "uq_organizations_slug"
        ):
            raise
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An organization with this slug already exists",
        ) from exc
    db.refresh(organization)
    return organization


def add_member(
    db: Session, organization_id: uuid.UUID, request: MembershipCreate
) -> Membership:
    if repositories.get_profile(db, request.profile_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Registered user not found",
        )
    membership = Membership(
        organization_id=organization_id,
        profile_id=request.profile_id,
        role="MEMBER",
        is_active=True,
    )
    db.add(membership)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if (
            getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            != "uq_membership_org_profile"
        ):
            raise
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User already has a membership in this organization",
        ) from exc
    db.refresh(membership)
    return membership


def update_member(
    db: Session,
    organization_id: uuid.UUID,
    membership_id: uuid.UUID,
    request: MembershipUpdate,
) -> Membership:
    repositories.lock_organization(db, organization_id)
    membership = repositories.get_membership(db, organization_id, membership_id)
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Membership not found",
        )
    removes_active_admin = (
        membership.role == "ADMIN"
        and membership.is_active
        and (request.role == "MEMBER" or request.is_active is False)
    )
    if (
        removes_active_admin
        and repositories.count_active_administrators(db, organization_id) <= 1
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The last active administrator cannot be demoted or deactivated",
        )

    if request.role is not None:
        membership.role = request.role
    if request.is_active is not None:
        membership.is_active = request.is_active
    db.commit()
    db.refresh(membership)
    return membership
