from fastapi import APIRouter

from app.modules.identity.routes.auth import router as auth_router
from app.modules.identity.routes.invitations import router as invitations_router
from app.modules.identity.routes.memberships import router as memberships_router
from app.modules.identity.routes.organizations import router as organizations_router
from app.modules.identity.routes.profiles import router as profiles_router
from app.modules.identity.routes.registrations import router as registrations_router

router = APIRouter()

router.include_router(auth_router)
router.include_router(profiles_router)
router.include_router(organizations_router)
router.include_router(memberships_router)
router.include_router(registrations_router)
router.include_router(invitations_router)
