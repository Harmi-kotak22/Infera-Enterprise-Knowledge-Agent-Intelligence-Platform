import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.rag.models import IndexingConfiguration


def list_configurations(
    db: Session,
    organization_id: uuid.UUID,
) -> list[IndexingConfiguration]:
    statement = (
        select(IndexingConfiguration)
        .where(IndexingConfiguration.organization_id == organization_id)
        .order_by(IndexingConfiguration.created_at, IndexingConfiguration.id)
    )
    return list(db.scalars(statement).all())


def get_configuration(
    db: Session,
    organization_id: uuid.UUID,
    configuration_id: uuid.UUID,
) -> IndexingConfiguration | None:
    statement = select(IndexingConfiguration).where(
        IndexingConfiguration.organization_id == organization_id,
        IndexingConfiguration.id == configuration_id,
    )
    return db.scalar(statement)


def get_default_configuration(
    db: Session,
    organization_id: uuid.UUID,
) -> IndexingConfiguration | None:
    statement = select(IndexingConfiguration).where(
        IndexingConfiguration.organization_id == organization_id,
        IndexingConfiguration.is_default.is_(True),
    )
    return db.scalar(statement)


def clear_default_configuration(
    db: Session,
    organization_id: uuid.UUID,
) -> None:
    current = get_default_configuration(db, organization_id)
    if current is not None:
        current.is_default = False
        db.flush()
