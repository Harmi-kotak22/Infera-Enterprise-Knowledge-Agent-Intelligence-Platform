import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core.config import Settings, get_settings
from app.modules.identity.dependencies import (
    ActiveMembership,
    AdminMembership,
    DatabaseSession,
)
from app.modules.rag.indexing.schemas import (
    IndexingConfigurationCreate,
    IndexingConfigurationRead,
    IndexingConfigurationUpdate,
)
from app.modules.rag.indexing.services import (
    create_configuration,
    get_configuration,
    list_configurations,
    set_default_configuration,
    update_configuration,
)

router = APIRouter(
    prefix="/organizations/{organization_id}/indexing-configurations",
    tags=["Indexing configurations"],
)


@router.post(
    "",
    response_model=IndexingConfigurationRead,
    status_code=status.HTTP_201_CREATED,
)
def create(
    organization_id: uuid.UUID,
    request: IndexingConfigurationCreate,
    membership: AdminMembership,
    db: DatabaseSession,
) -> IndexingConfigurationRead:
    return create_configuration(db, organization_id, membership.profile_id, request)


@router.get("", response_model=list[IndexingConfigurationRead])
def list_all(
    organization_id: uuid.UUID,
    _: ActiveMembership,
    db: DatabaseSession,
) -> list[IndexingConfigurationRead]:
    return list_configurations(db, organization_id)


@router.get("/{configuration_id}", response_model=IndexingConfigurationRead)
def get_one(
    organization_id: uuid.UUID,
    configuration_id: uuid.UUID,
    _: ActiveMembership,
    db: DatabaseSession,
) -> IndexingConfigurationRead:
    return get_configuration(db, organization_id, configuration_id)


@router.patch("/{configuration_id}", response_model=IndexingConfigurationRead)
def update(
    organization_id: uuid.UUID,
    configuration_id: uuid.UUID,
    request: IndexingConfigurationUpdate,
    _: AdminMembership,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> IndexingConfigurationRead:
    return update_configuration(
        db, organization_id, configuration_id, request, settings
    )


@router.put(
    "/{configuration_id}/default",
    response_model=IndexingConfigurationRead,
)
def make_default(
    organization_id: uuid.UUID,
    configuration_id: uuid.UUID,
    _: AdminMembership,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> IndexingConfigurationRead:
    return set_default_configuration(
        db, organization_id, configuration_id, settings
    )
