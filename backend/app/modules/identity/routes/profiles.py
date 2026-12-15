from fastapi import APIRouter

from app.modules.identity import repositories
from app.modules.identity.dependencies import CurrentUser, DatabaseSession
from app.modules.identity.schemas import (
    ActiveOrganizationRead,
    ProfileRead,
    ProfileUpdate,
    UserCapabilitiesRead,
)
from app.modules.identity.services import get_or_create_profile, update_profile

router = APIRouter(prefix="/profiles", tags=["Profiles"])


@router.get("/me", response_model=ProfileRead)
def read_my_profile(user: CurrentUser, db: DatabaseSession) -> ProfileRead:
    email = user.claims.get("email")
    return get_or_create_profile(
        db, user.id, user.display_name, email if isinstance(email, str) else None
    )


@router.patch("/me", response_model=ProfileRead)
def update_my_profile(
    request: ProfileUpdate, user: CurrentUser, db: DatabaseSession
) -> ProfileRead:
    email = user.claims.get("email")
    return update_profile(
        db, user.id, request.display_name, email if isinstance(email, str) else None
    )


@router.get("/me/capabilities", response_model=UserCapabilitiesRead)
def read_my_capabilities(
    user: CurrentUser, db: DatabaseSession
) -> UserCapabilitiesRead:
    organizations = repositories.list_active_organizations_for_profile(db, user.id)
    return UserCapabilitiesRead(
        is_platform_admin=repositories.get_platform_admin(db, user.id) is not None,
        organizations=[
            ActiveOrganizationRead(
                id=organization.id,
                name=organization.name,
                slug=organization.slug,
                role=membership.role,
            )
            for organization, membership in organizations
        ],
    )
