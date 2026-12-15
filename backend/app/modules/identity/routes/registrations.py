import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.config import Settings, get_settings
from app.modules.identity import repositories
from app.modules.identity.dependencies import (
    CurrentUser,
    DatabaseSession,
    PlatformAdministrator,
)
from app.modules.identity.registration_services import (
    approve_registration_request,
    create_registration_request,
    get_owned_registration_request,
    reject_registration_request,
)
from app.modules.identity.schemas import (
    OrganizationApprovalRequest,
    OrganizationRegistrationCreate,
    OrganizationRegistrationRead,
    OrganizationRejectionRequest,
)
from app.modules.identity.services import verified_email_from_access_token

router = APIRouter(tags=["Organization registration"])
applicant_router = APIRouter(prefix="/organization-registrations")
platform_router = APIRouter(prefix="/platform/organization-registrations")


@applicant_router.post(
    "",
    response_model=OrganizationRegistrationRead,
    status_code=status.HTTP_201_CREATED,
)
async def submit_registration(
    request: OrganizationRegistrationCreate,
    user: CurrentUser,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> OrganizationRegistrationRead:
    email = await verified_email_from_access_token(settings, user.id, user.access_token)
    return create_registration_request(db, user.id, user.display_name, email, request)


@applicant_router.get("", response_model=list[OrganizationRegistrationRead])
def list_my_registration_requests(
    user: CurrentUser, db: DatabaseSession
) -> list[OrganizationRegistrationRead]:
    return repositories.list_registration_requests_for_profile(db, user.id)


@applicant_router.get("/{request_id}", response_model=OrganizationRegistrationRead)
def get_my_registration_request(
    request_id: uuid.UUID, user: CurrentUser, db: DatabaseSession
) -> OrganizationRegistrationRead:
    return get_owned_registration_request(db, user.id, request_id)


@platform_router.get("", response_model=list[OrganizationRegistrationRead])
def list_requests_for_review(
    _: PlatformAdministrator,
    db: DatabaseSession,
    request_status: Annotated[
        Literal["PENDING", "APPROVED", "REJECTED"] | None,
        Query(alias="status"),
    ] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[OrganizationRegistrationRead]:
    return repositories.list_registration_requests(
        db, status_filter=request_status, offset=offset, limit=limit
    )


@platform_router.get("/{request_id}", response_model=OrganizationRegistrationRead)
def get_request_for_review(
    request_id: uuid.UUID, _: PlatformAdministrator, db: DatabaseSession
) -> OrganizationRegistrationRead:
    registration = repositories.get_registration_request(db, request_id)
    if registration is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization registration request not found",
        )
    return registration


@platform_router.post(
    "/{request_id}/approve", response_model=OrganizationRegistrationRead
)
def approve_request(
    request_id: uuid.UUID,
    admin: PlatformAdministrator,
    db: DatabaseSession,
    request: OrganizationApprovalRequest | None = None,
) -> OrganizationRegistrationRead:
    return approve_registration_request(
        db,
        request_id,
        admin.id,
        request.organization_slug if request else None,
    )


@platform_router.post(
    "/{request_id}/reject", response_model=OrganizationRegistrationRead
)
def reject_request(
    request_id: uuid.UUID,
    admin: PlatformAdministrator,
    db: DatabaseSession,
    request: OrganizationRejectionRequest | None = None,
) -> OrganizationRegistrationRead:
    return reject_registration_request(
        db,
        request_id,
        admin.id,
        request.rejection_reason if request else None,
    )


router.include_router(applicant_router)
router.include_router(platform_router)
