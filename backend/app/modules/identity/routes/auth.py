from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.modules.identity.dependencies import TokenAuthenticatedUser
from app.modules.identity.schemas import AuthStatusRead, LoginRequest, RegisterRequest
from app.modules.identity.services import (
    login_user,
    register_user,
    supabase_user_from_access_token,
)
from db.session import get_db

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.get("/status", response_model=AuthStatusRead)
async def auth_status(
    user: TokenAuthenticatedUser,
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthStatusRead:
    auth_user = await supabase_user_from_access_token(
        settings, user.id, user.access_token
    )
    return AuthStatusRead(
        email_verified=bool(
            auth_user.get("email_confirmed_at") or auth_user.get("confirmed_at")
        )
    )


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    request: RegisterRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return await register_user(db, settings, request)


@router.post("/login")
async def login(
    request: LoginRequest,
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    response = await login_user(settings, request)
    return JSONResponse(content=response)
