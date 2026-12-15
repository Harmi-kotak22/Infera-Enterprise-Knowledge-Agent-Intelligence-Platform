import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.config import Settings, get_settings
from app.modules.identity import repositories
from app.modules.identity.dependencies import (
    AdminMembership,
    CurrentUser,
    DatabaseSession,
)
from app.modules.identity.invitation_services import (
    accept_invitation,
    create_invitation,
    get_valid_invitation,
    replace_invitation,
    revoke_invitation,
)
from app.modules.identity.models import OrganizationInvitation
from app.modules.identity.schemas import (
    InvitationAcceptanceRead,
    InvitationTokenRequest,
    InvitationValidationRead,
    MemberProfileRead,
    MembershipRead,
    OrganizationInvitationCreate,
    OrganizationInvitationCreated,
    OrganizationInvitationRead,
)
from app.modules.identity.services import verified_email_from_access_token

router = APIRouter(tags=["Organization invitations"])
organization_router = APIRouter(prefix="/organizations/{organization_id}/invitations")
public_router = APIRouter(prefix="/invitations")


def _invitation_response(
    invitation: OrganizationInvitation,
) -> OrganizationInvitationRead:
    response = OrganizationInvitationRead.model_validate(invitation)
    if response.status == "PENDING" and response.expires_at <= datetime.now(UTC):
        return response.model_copy(update={"status": "EXPIRED"})
    return response


def _created_response(
    invitation: OrganizationInvitation, invitation_url: str
) -> OrganizationInvitationCreated:
    response = OrganizationInvitationRead.model_validate(invitation)
    if response.status == "PENDING" and response.expires_at <= datetime.now(UTC):
        response = response.model_copy(update={"status": "EXPIRED"})
    return OrganizationInvitationCreated.model_validate(
        {**response.model_dump(), "invitation_url": invitation_url}
    )


@organization_router.post(
    "",
    response_model=OrganizationInvitationCreated,
    status_code=status.HTTP_201_CREATED,
)
def create(
    organization_id: uuid.UUID,
    request: OrganizationInvitationCreate,
    user: CurrentUser,
    _: AdminMembership,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> OrganizationInvitationCreated:
    invitation, invitation_url = create_invitation(
        db, settings, organization_id, user.id, request
    )
    return _created_response(invitation, invitation_url)


@organization_router.get("", response_model=list[OrganizationInvitationRead])
def list_all(
    organization_id: uuid.UUID,
    _: AdminMembership,
    db: DatabaseSession,
) -> list[OrganizationInvitationRead]:
    return [
        _invitation_response(invitation)
        for invitation in repositories.list_invitations(db, organization_id)
    ]


@organization_router.post(
    "/{invitation_id}/revoke", response_model=OrganizationInvitationRead
)
def revoke(
    organization_id: uuid.UUID,
    invitation_id: uuid.UUID,
    user: CurrentUser,
    _: AdminMembership,
    db: DatabaseSession,
) -> OrganizationInvitationRead:
    invitation = revoke_invitation(db, organization_id, invitation_id, user.id)
    return _invitation_response(invitation)


@organization_router.post(
    "/{invitation_id}/replace",
    response_model=OrganizationInvitationCreated,
    status_code=status.HTTP_201_CREATED,
)
def replace(
    organization_id: uuid.UUID,
    invitation_id: uuid.UUID,
    user: CurrentUser,
    _: AdminMembership,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> OrganizationInvitationCreated:
    invitation, invitation_url = replace_invitation(
        db, settings, organization_id, invitation_id, user.id
    )
    return _created_response(invitation, invitation_url)


@public_router.post("/validate", response_model=InvitationValidationRead)
def validate(
    request: InvitationTokenRequest, db: DatabaseSession
) -> InvitationValidationRead:
    invitation, organization = get_valid_invitation(db, request.token)
    return InvitationValidationRead(
        organization_name=organization.name,
        expires_at=invitation.expires_at,
    )


@public_router.post("/accept", response_model=InvitationAcceptanceRead)
async def accept(
    request: InvitationTokenRequest,
    user: CurrentUser,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> InvitationAcceptanceRead:
    email = await verified_email_from_access_token(settings, user.id, user.access_token)
    membership, organization = accept_invitation(
        db, request.token, user.id, user.display_name, email
    )
    profile = repositories.get_profile(db, user.id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Accepted membership profile could not be loaded",
        )
    return InvitationAcceptanceRead(
        membership=MembershipRead(
            id=membership.id,
            organization_id=membership.organization_id,
            role=membership.role,
            is_active=membership.is_active,
            created_at=membership.created_at,
            profile=MemberProfileRead(id=profile.id, display_name=profile.display_name),
        ),
        organization_name=organization.name,
    )


router.include_router(organization_router)
router.include_router(public_router)
