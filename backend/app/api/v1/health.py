from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import Settings, get_settings


router = APIRouter(tags=["Health"])


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


@router.get("/health", response_model=HealthResponse)
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:

    return HealthResponse(
        status="healthy", service=settings.APP_NAME, version=settings.APP_VERSION
    )
