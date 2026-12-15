import uuid
from functools import lru_cache
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.modules.identity import repositories
from app.modules.identity.models import Membership
from app.modules.identity.services import verified_email_from_access_token
from db.session import get_db

bearer_scheme = HTTPBearer(auto_error=False)


class AuthenticatedUser:
    def __init__(
        self,
        user_id: uuid.UUID,
        claims: dict[str, Any],
        access_token: str | None = None,
    ):
        self.id = user_id
        self.claims = claims
        self.access_token = access_token

    @property
    def display_name(self) -> str:
        metadata = self.claims.get("user_metadata")
        if isinstance(metadata, dict):
            name = metadata.get("display_name") or metadata.get("full_name")
            if isinstance(name, str) and name.strip():
                return name.strip()[:255]
        email = self.claims.get("email")
        if isinstance(email, str) and "@" in email:
            return email.split("@", 1)[0][:255] or "User"
        return "User"


@lru_cache(maxsize=8)
def _jwks_client(url: str) -> PyJWKClient:
    return PyJWKClient(url, cache_keys=True)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthenticatedUser:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not settings.SUPABASE_URL:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Auth is not configured",
        )

    issuer = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1"
    jwks_url = f"{issuer}/.well-known/jwks.json"
    try:
        header = jwt.get_unverified_header(credentials.credentials)
        algorithm = header.get("alg")
        if algorithm == "HS256" and settings.SUPABASE_JWT_SECRET:
            key = settings.SUPABASE_JWT_SECRET
            algorithms = ["HS256"]
        elif algorithm in {"ES256", "RS256"}:
            key = (
                _jwks_client(jwks_url)
                .get_signing_key_from_jwt(credentials.credentials)
                .key
            )
            algorithms = ["ES256", "RS256"]
        else:
            raise jwt.InvalidAlgorithmError("Unsupported access token algorithm")

        claims = jwt.decode(
            credentials.credentials,
            key,
            algorithms=algorithms,
            audience=settings.SUPABASE_JWT_AUDIENCE,
            issuer=issuer,
            options={"require": ["exp", "sub", "iss", "aud"]},
        )
        if claims.get("role") != "authenticated":
            raise jwt.InvalidTokenError("Token is not a Supabase user token")
        user_id = uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, PyJWKClientError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    return AuthenticatedUser(user_id, claims, credentials.credentials)


async def require_verified_user(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthenticatedUser:
    await verified_email_from_access_token(settings, user.id, user.access_token)
    return user


def get_active_membership(
    organization_id: uuid.UUID,
    user: Annotated[AuthenticatedUser, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Membership:
    membership = repositories.get_active_membership(db, organization_id, user.id)
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active organization membership required",
        )
    return membership


def require_admin(
    membership: Annotated[Membership, Depends(get_active_membership)],
) -> Membership:
    if membership.role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization administrator role required",
        )
    return membership


def require_platform_admin(
    user: Annotated[AuthenticatedUser, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AuthenticatedUser:
    if repositories.get_platform_admin(db, user.id) is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator authorization required",
        )
    return user


CurrentUser = Annotated[AuthenticatedUser, Depends(require_verified_user)]
TokenAuthenticatedUser = Annotated[AuthenticatedUser, Depends(get_current_user)]
DatabaseSession = Annotated[Session, Depends(get_db)]
ActiveMembership = Annotated[Membership, Depends(get_active_membership)]
AdminMembership = Annotated[Membership, Depends(require_admin)]
PlatformAdministrator = Annotated[AuthenticatedUser, Depends(require_platform_admin)]
