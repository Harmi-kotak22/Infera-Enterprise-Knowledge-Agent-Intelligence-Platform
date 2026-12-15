import uuid

from fastapi import APIRouter, HTTPException, status

from app.modules.identity import repositories
from app.modules.identity.dependencies import AdminMembership, DatabaseSession
from app.modules.identity.models import Membership, Profile
from app.modules.identity.schemas import (
    MemberProfileRead,
    MembershipRead,
    MembershipUpdate,
)
from app.modules.identity.services import update_member

router = APIRouter(
    prefix="/organizations/{organization_id}/members",
    tags=["Organization members"],
)


def _membership_response(membership: Membership, profile: Profile) -> MembershipRead:
    return MembershipRead(
        id=membership.id,
        organization_id=membership.organization_id,
        role=membership.role,
        is_active=membership.is_active,
        created_at=membership.created_at,
        profile=MemberProfileRead(id=profile.id, display_name=profile.display_name),
    )


@router.get("", response_model=list[MembershipRead])
def list_members(
    organization_id: uuid.UUID,
    _: AdminMembership,
    db: DatabaseSession,
) -> list[MembershipRead]:
    return [
        _membership_response(membership, profile)
        for membership, profile in repositories.list_memberships(db, organization_id)
    ]


@router.post("", status_code=status.HTTP_410_GONE, deprecated=True)
def add(
    organization_id: uuid.UUID,
    _admin: AdminMembership,
) -> None:
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="Direct member addition is disabled; use an organization invitation",
    )


@router.patch("/{membership_id}", response_model=MembershipRead)
def update(
    organization_id: uuid.UUID,
    membership_id: uuid.UUID,
    request: MembershipUpdate,
    _: AdminMembership,
    db: DatabaseSession,
) -> MembershipRead:
    membership = update_member(db, organization_id, membership_id, request)
    profile = repositories.get_profile(db, membership.profile_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Registered user not found")
    return _membership_response(membership, profile)
