import re
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.identity import repositories
from app.modules.identity.models import OrganizationRegistrationRequest
from app.modules.identity.schemas import OrganizationRegistrationCreate
from app.modules.identity.services import create_organization_in_transaction


def create_registration_request(
    db: Session,
    profile_id: uuid.UUID,
    display_name: str,
    verified_email: str,
    request: OrganizationRegistrationCreate,
) -> OrganizationRegistrationRequest:
    repositories.ensure_profile(db, profile_id, display_name, verified_email)
    registration = OrganizationRegistrationRequest(
        requested_by=profile_id,
        organization_name=request.organization_name,
        organization_domain=request.organization_domain,
        organization_website=(
            str(request.organization_website)
            if request.organization_website is not None
            else None
        ),
    )
    db.add(registration)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if (
            getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            == "uq_org_registration_pending_by_requester"
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You already have a pending organization registration",
            ) from exc
        raise
    db.refresh(registration)
    return registration


def get_owned_registration_request(
    db: Session, profile_id: uuid.UUID, request_id: uuid.UUID
) -> OrganizationRegistrationRequest:
    registration = repositories.get_registration_request(db, request_id)
    if registration is None or registration.requested_by != profile_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization registration request not found",
        )
    return registration


def _default_organization_slug(registration: OrganizationRegistrationRequest) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", registration.organization_name.casefold())
    slug = slug.strip("-")[:100].strip("-")
    if not slug:
        domain_label = registration.organization_domain.split(".", 1)[0]
        slug = re.sub(r"[^a-z0-9]+", "-", domain_label).strip("-")[:100].strip("-")
    return slug


def _is_slug_conflict(exc: IntegrityError) -> bool:
    return (
        getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        == "uq_organizations_slug"
    )


def approve_registration_request(
    db: Session,
    request_id: uuid.UUID,
    platform_admin_id: uuid.UUID,
    organization_slug: str | None,
) -> OrganizationRegistrationRequest:
    registration = repositories.lock_registration_request(db, request_id)
    if registration is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization registration request not found",
        )
    if registration.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Organization registration request has already been reviewed",
        )

    slug = organization_slug or _default_organization_slug(registration)
    if not slug:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide an organization slug for this request",
        )
    try:
        organization = create_organization_in_transaction(
            db,
            registration.requested_by,
            registration.organization_name,
            slug,
        )
        registration.status = "APPROVED"
        registration.reviewed_by = platform_admin_id
        registration.reviewed_at = datetime.now(UTC)
        registration.approved_organization_id = organization.id
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _is_slug_conflict(exc):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An organization with this slug already exists",
            ) from exc
        raise
    db.refresh(registration)
    return registration


def reject_registration_request(
    db: Session,
    request_id: uuid.UUID,
    platform_admin_id: uuid.UUID,
    rejection_reason: str | None,
) -> OrganizationRegistrationRequest:
    registration = repositories.lock_registration_request(db, request_id)
    if registration is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization registration request not found",
        )
    if registration.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Organization registration request has already been reviewed",
        )
    registration.status = "REJECTED"
    registration.reviewed_by = platform_admin_id
    registration.reviewed_at = datetime.now(UTC)
    registration.rejection_reason = rejection_reason or None
    db.commit()
    db.refresh(registration)
    return registration
