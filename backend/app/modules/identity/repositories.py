import uuid

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.modules.identity.models import (
    Membership,
    Organization,
    OrganizationInvitation,
    OrganizationRegistrationRequest,
    PlatformAdmin,
    Profile,
)


def get_profile(db: Session, profile_id: uuid.UUID) -> Profile | None:
    return db.get(Profile, profile_id)


def ensure_profile(
    db: Session,
    profile_id: uuid.UUID,
    display_name: str,
    email: str | None = None,
) -> Profile:
    values = {"id": profile_id, "display_name": display_name}
    if email:
        values["email"] = email.casefold()
    updates = {"email": email.casefold()} if email else {}
    statement = insert(Profile).values(**values)
    if updates:
        statement = statement.on_conflict_do_update(
            index_elements=[Profile.id], set_=updates
        )
    else:
        statement = statement.on_conflict_do_nothing(index_elements=[Profile.id])
    db.execute(statement)
    profile = db.get(Profile, profile_id)
    if profile is None:
        raise RuntimeError("Profile upsert did not produce a profile")
    return profile


def upsert_profile(
    db: Session,
    profile_id: uuid.UUID,
    display_name: str,
    email: str | None = None,
) -> Profile:
    values = {"id": profile_id, "display_name": display_name}
    updates = {"display_name": display_name}
    if email:
        normalized_email = email.casefold()
        values["email"] = normalized_email
        updates["email"] = normalized_email
    statement = (
        insert(Profile)
        .values(**values)
        .on_conflict_do_update(
            index_elements=[Profile.id],
            set_=updates,
        )
    )
    db.execute(statement)
    profile = db.get(Profile, profile_id)
    if profile is None:
        raise RuntimeError("Profile upsert did not produce a profile")
    return profile


def list_organizations_for_profile(
    db: Session, profile_id: uuid.UUID
) -> list[Organization]:
    statement = (
        select(Organization)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(
            Membership.profile_id == profile_id,
            Membership.is_active.is_(True),
        )
        .order_by(Organization.created_at, Organization.id)
    )
    return list(db.scalars(statement))


def list_active_organizations_for_profile(
    db: Session, profile_id: uuid.UUID
) -> list[tuple[Organization, Membership]]:
    statement = (
        select(Organization, Membership)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(
            Membership.profile_id == profile_id,
            Membership.is_active.is_(True),
        )
        .order_by(Organization.created_at, Organization.id)
    )
    return list(db.execute(statement).tuples())


def get_organization(db: Session, organization_id: uuid.UUID) -> Organization | None:
    return db.get(Organization, organization_id)


def get_active_membership(
    db: Session, organization_id: uuid.UUID, profile_id: uuid.UUID
) -> Membership | None:
    statement = select(Membership).where(
        Membership.organization_id == organization_id,
        Membership.profile_id == profile_id,
        Membership.is_active.is_(True),
    )
    return db.scalar(statement)


def list_memberships(
    db: Session, organization_id: uuid.UUID
) -> list[tuple[Membership, Profile]]:
    statement = (
        select(Membership, Profile)
        .join(Profile, Profile.id == Membership.profile_id)
        .where(Membership.organization_id == organization_id)
        .order_by(Membership.created_at, Membership.id)
    )
    return list(db.execute(statement).tuples())


def get_membership(
    db: Session, organization_id: uuid.UUID, membership_id: uuid.UUID
) -> Membership | None:
    statement = select(Membership).where(
        Membership.organization_id == organization_id,
        Membership.id == membership_id,
    )
    return db.scalar(statement)


def get_platform_admin(db: Session, profile_id: uuid.UUID) -> PlatformAdmin | None:
    statement = select(PlatformAdmin).where(
        PlatformAdmin.profile_id == profile_id,
        PlatformAdmin.is_active.is_(True),
    )
    return db.scalar(statement)


def get_registration_request(
    db: Session, request_id: uuid.UUID, *, for_update: bool = False
) -> OrganizationRegistrationRequest | None:
    statement = select(OrganizationRegistrationRequest).where(
        OrganizationRegistrationRequest.id == request_id
    )
    if for_update:
        statement = statement.with_for_update()
    return db.scalar(statement)


def list_registration_requests(
    db: Session,
    *,
    status_filter: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[OrganizationRegistrationRequest]:
    statement = select(OrganizationRegistrationRequest)
    if status_filter:
        statement = statement.where(
            OrganizationRegistrationRequest.status == status_filter
        )
    statement = (
        statement.order_by(
            OrganizationRegistrationRequest.created_at.desc(),
            OrganizationRegistrationRequest.id,
        )
        .offset(offset)
        .limit(limit)
    )
    return list(db.scalars(statement))


def list_registration_requests_for_profile(
    db: Session, profile_id: uuid.UUID
) -> list[OrganizationRegistrationRequest]:
    statement = (
        select(OrganizationRegistrationRequest)
        .where(OrganizationRegistrationRequest.requested_by == profile_id)
        .order_by(
            OrganizationRegistrationRequest.created_at.desc(),
            OrganizationRegistrationRequest.id,
        )
    )
    return list(db.scalars(statement))


def lock_registration_request(
    db: Session, request_id: uuid.UUID
) -> OrganizationRegistrationRequest | None:
    return get_registration_request(db, request_id, for_update=True)


def get_membership_for_profile(
    db: Session, organization_id: uuid.UUID, profile_id: uuid.UUID
) -> Membership | None:
    statement = select(Membership).where(
        Membership.organization_id == organization_id,
        Membership.profile_id == profile_id,
    )
    return db.scalar(statement)


def get_membership_by_email(
    db: Session, organization_id: uuid.UUID, email: str
) -> Membership | None:
    statement = (
        select(Membership)
        .join(Profile, Profile.id == Membership.profile_id)
        .where(
            Membership.organization_id == organization_id,
            Profile.email == email.casefold(),
        )
    )
    return db.scalar(statement)


def get_invitation_by_hash(
    db: Session, token_hash: str, *, for_update: bool = False
) -> OrganizationInvitation | None:
    statement = select(OrganizationInvitation).where(
        OrganizationInvitation.token_hash == token_hash
    )
    if for_update:
        statement = statement.with_for_update()
    return db.scalar(statement)


def get_invitation(
    db: Session,
    organization_id: uuid.UUID,
    invitation_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> OrganizationInvitation | None:
    statement = select(OrganizationInvitation).where(
        OrganizationInvitation.organization_id == organization_id,
        OrganizationInvitation.id == invitation_id,
    )
    if for_update:
        statement = statement.with_for_update()
    return db.scalar(statement)


def list_invitations(
    db: Session, organization_id: uuid.UUID
) -> list[OrganizationInvitation]:
    statement = (
        select(OrganizationInvitation)
        .where(OrganizationInvitation.organization_id == organization_id)
        .order_by(
            OrganizationInvitation.created_at.desc(),
            OrganizationInvitation.id,
        )
    )
    return list(db.scalars(statement))


def get_pending_invitation_by_email(
    db: Session, organization_id: uuid.UUID, email: str
) -> OrganizationInvitation | None:
    statement = select(OrganizationInvitation).where(
        OrganizationInvitation.organization_id == organization_id,
        func.lower(OrganizationInvitation.email) == email.casefold(),
        OrganizationInvitation.status == "PENDING",
    )
    return db.scalar(statement)


def expire_pending_invitations_for_email(
    db: Session, organization_id: uuid.UUID, email: str, now
) -> None:
    statement = (
        update(OrganizationInvitation)
        .where(
            OrganizationInvitation.organization_id == organization_id,
            func.lower(OrganizationInvitation.email) == email.casefold(),
            OrganizationInvitation.status == "PENDING",
            OrganizationInvitation.expires_at <= now,
        )
        .values(status="EXPIRED", updated_at=now)
    )
    db.execute(statement)


def count_active_administrators(db: Session, organization_id: uuid.UUID) -> int:
    statement = (
        select(func.count())
        .select_from(Membership)
        .where(
            Membership.organization_id == organization_id,
            Membership.role == "ADMIN",
            Membership.is_active.is_(True),
        )
    )
    return db.scalar(statement) or 0


def lock_organization(db: Session, organization_id: uuid.UUID) -> bool:
    statement = (
        select(Organization.id)
        .where(Organization.id == organization_id)
        .with_for_update()
    )
    return db.scalar(statement) is not None
