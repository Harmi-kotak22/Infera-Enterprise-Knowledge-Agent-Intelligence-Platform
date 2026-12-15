import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.identity import repositories
from app.modules.identity.models import Membership, Organization, OrganizationInvitation
from app.modules.identity.schemas import OrganizationInvitationCreate


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _lock_organization_for_admin(
    db: Session, organization_id: uuid.UUID, profile_id: uuid.UUID
) -> Organization:
    if not repositories.lock_organization(db, organization_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found",
        )
    organization = repositories.get_organization(db, organization_id)
    membership = repositories.get_active_membership(db, organization_id, profile_id)
    if membership is None or membership.role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization administrator role required",
        )
    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found",
        )
    return organization


def _check_existing_membership(
    db: Session, organization_id: uuid.UUID, email: str
) -> None:
    if repositories.get_membership_by_email(db, organization_id, email):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This user already has a membership in the organization",
        )


def _new_invitation(
    db: Session,
    settings: Settings,
    organization_id: uuid.UUID,
    email: str,
    role: str,
    invited_by: uuid.UUID,
) -> tuple[OrganizationInvitation, str]:
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    invitation = OrganizationInvitation(
        organization_id=organization_id,
        email=email,
        role=role,
        token_hash=_token_hash(token),
        invited_by=invited_by,
        expires_at=now
        + timedelta(hours=settings.ORGANIZATION_INVITATION_EXPIRATION_HOURS),
    )
    db.add(invitation)
    query = urlencode({"token": token})
    invitation_url = (
        f"{str(settings.FRONTEND_BASE_URL).rstrip('/')}/accept-invitation?{query}"
    )
    return invitation, invitation_url


def _commit_invitation(
    db: Session, invitation: OrganizationInvitation, token: str
) -> tuple[OrganizationInvitation, str]:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if (
            getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            == "uq_org_invitation_pending_email"
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A pending invitation already exists for this email",
            ) from exc
        raise
    db.refresh(invitation)
    return invitation, token


def create_invitation(
    db: Session,
    settings: Settings,
    organization_id: uuid.UUID,
    inviter_id: uuid.UUID,
    request: OrganizationInvitationCreate,
) -> tuple[OrganizationInvitation, str]:
    _lock_organization_for_admin(db, organization_id, inviter_id)
    email = str(request.email).strip().casefold()
    now = datetime.now(UTC)
    repositories.expire_pending_invitations_for_email(db, organization_id, email, now)
    db.flush()
    _check_existing_membership(db, organization_id, email)
    if repositories.get_pending_invitation_by_email(db, organization_id, email):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A pending invitation already exists for this email",
        )
    invitation, invitation_url = _new_invitation(
        db, settings, organization_id, email, request.role, inviter_id
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if (
            getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            == "uq_org_invitation_pending_email"
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A pending invitation already exists for this email",
            ) from exc
        raise
    db.refresh(invitation)
    return invitation, invitation_url


def replace_invitation(
    db: Session,
    settings: Settings,
    organization_id: uuid.UUID,
    invitation_id: uuid.UUID,
    inviter_id: uuid.UUID,
) -> tuple[OrganizationInvitation, str]:
    _lock_organization_for_admin(db, organization_id, inviter_id)
    previous = repositories.get_invitation(
        db, organization_id, invitation_id, for_update=True
    )
    if previous is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found",
        )
    if previous.status == "ACCEPTED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An accepted invitation cannot be replaced",
        )
    email, role = previous.email, previous.role
    previous.status = (
        "EXPIRED"
        if previous.status == "PENDING" and previous.expires_at <= datetime.now(UTC)
        else "REVOKED"
    )
    now = datetime.now(UTC)
    repositories.expire_pending_invitations_for_email(db, organization_id, email, now)
    db.flush()
    _check_existing_membership(db, organization_id, email)
    pending = repositories.get_pending_invitation_by_email(db, organization_id, email)
    if pending is not None and pending.id != previous.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A pending invitation already exists for this email",
        )
    invitation, invitation_url = _new_invitation(
        db, settings, organization_id, email, role, inviter_id
    )
    return _commit_invitation(db, invitation, invitation_url)


def revoke_invitation(
    db: Session,
    organization_id: uuid.UUID,
    invitation_id: uuid.UUID,
    inviter_id: uuid.UUID,
) -> OrganizationInvitation:
    _lock_organization_for_admin(db, organization_id, inviter_id)
    invitation = repositories.get_invitation(
        db, organization_id, invitation_id, for_update=True
    )
    if invitation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found",
        )
    if invitation.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only pending invitations can be revoked",
        )
    invitation.status = (
        "EXPIRED" if invitation.expires_at <= datetime.now(UTC) else "REVOKED"
    )
    db.commit()
    db.refresh(invitation)
    return invitation


def get_valid_invitation(
    db: Session, token: str
) -> tuple[OrganizationInvitation, Organization]:
    invitation = repositories.get_invitation_by_hash(db, _token_hash(token))
    now = datetime.now(UTC)
    if (
        invitation is None
        or invitation.status != "PENDING"
        or invitation.expires_at <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Invitation is invalid, expired, or no longer active",
        )
    organization = repositories.get_organization(db, invitation.organization_id)
    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Invitation organization is no longer available",
        )
    return invitation, organization


def accept_invitation(
    db: Session,
    token: str,
    profile_id: uuid.UUID,
    display_name: str,
    verified_email: str,
) -> tuple[Membership, Organization]:
    token_hash = _token_hash(token)
    initial = repositories.get_invitation_by_hash(db, token_hash)
    if initial is None:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Invitation is invalid, expired, or no longer active",
        )
    if not repositories.lock_organization(db, initial.organization_id):
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Invitation organization is no longer available",
        )
    invitation = repositories.get_invitation_by_hash(db, token_hash, for_update=True)
    now = datetime.now(UTC)
    if (
        invitation is None
        or invitation.status != "PENDING"
        or invitation.expires_at <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Invitation is invalid, expired, or no longer active",
        )
    email = verified_email.strip().casefold()
    if invitation.email.casefold() != email:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The verified email address does not match this invitation",
        )
    organization = repositories.get_organization(db, invitation.organization_id)
    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Invitation organization is no longer available",
        )

    inviter_membership = repositories.get_active_membership(
        db, invitation.organization_id, invitation.invited_by
    )
    if inviter_membership is None or inviter_membership.role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="The inviting administrator is no longer authorized",
        )
    if repositories.get_membership_for_profile(
        db, invitation.organization_id, profile_id
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An existing membership must be managed by an organization administrator",
        )

    repositories.ensure_profile(db, profile_id, display_name, email)
    membership = Membership(
        organization_id=invitation.organization_id,
        profile_id=profile_id,
        role=invitation.role,
        is_active=True,
    )
    invitation.status = "ACCEPTED"
    invitation.accepted_at = now
    invitation.accepted_by = profile_id
    db.add(membership)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if (
            getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            == "uq_membership_org_profile"
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An existing membership must be managed by an organization administrator",
            ) from exc
        raise
    db.refresh(membership)
    return membership, organization
