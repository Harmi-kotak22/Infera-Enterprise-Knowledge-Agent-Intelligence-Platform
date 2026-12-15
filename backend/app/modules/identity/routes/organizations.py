import uuid

from fastapi import APIRouter, HTTPException, status

from app.modules.identity import repositories
from app.modules.identity.dependencies import (
    ActiveMembership,
    AdminMembership,
    CurrentUser,
    DatabaseSession,
)
from app.modules.identity.schemas import OrganizationRead, OrganizationUpdate
from app.modules.identity.services import update_organization

router = APIRouter(prefix="/organizations", tags=["Organizations"])


@router.post(
    "",
    status_code=status.HTTP_410_GONE,
    deprecated=True,
)
def create() -> None:
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="Direct organization creation is disabled; submit a registration request",
    )


@router.get("", response_model=list[OrganizationRead])
def list_mine(user: CurrentUser, db: DatabaseSession) -> list[OrganizationRead]:
    return repositories.list_organizations_for_profile(db, user.id)


@router.get("/{organization_id}", response_model=OrganizationRead)
def get_one(
    organization_id: uuid.UUID,
    _: ActiveMembership,
    db: DatabaseSession,
) -> OrganizationRead:
    organization = repositories.get_organization(db, organization_id)
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return organization


@router.patch("/{organization_id}", response_model=OrganizationRead)
def update(
    organization_id: uuid.UUID,
    request: OrganizationUpdate,
    _: AdminMembership,
    db: DatabaseSession,
) -> OrganizationRead:
    organization = repositories.get_organization(db, organization_id)
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return update_organization(db, organization, request)
