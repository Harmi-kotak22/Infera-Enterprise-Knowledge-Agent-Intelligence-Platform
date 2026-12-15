import uuid

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.modules.rag.indexing import repositories
from app.modules.rag.indexing.jobs import sync_document_version_statuses
from app.modules.rag.indexing.schemas import (
    IndexingConfigurationCreate,
    IndexingConfigurationUpdate,
)
from app.modules.rag.indexing.tokenization import load_tokenizer_bundle
from app.modules.rag.models import IndexingConfiguration


def _validate_model_chunk_size(chunk_size: int, settings: Settings) -> None:
    try:
        bundle = load_tokenizer_bundle(
            revision=settings.INDEXING_TOKENIZER_REVISION,
            cache_dir=str(settings.INDEXING_MODEL_CACHE_DIR.expanduser()),
        )
    except (ImportError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The supported embedding tokenizer is unavailable",
        ) from exc
    max_content_tokens = min(
        bundle.max_content_tokens,
        settings.INDEXING_MAX_SEQUENCE_TOKENS - bundle.special_token_count,
    )
    if chunk_size > max_content_tokens:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Chunk size exceeds the supported model input limit "
                f"({max_content_tokens} content tokens after special tokens)"
            ),
        )


def _validate_pair(
    chunk_size: int,
    chunk_overlap: int,
    settings: Settings,
) -> None:
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Chunk overlap must be non-negative and smaller than chunk size",
        )
    _validate_model_chunk_size(chunk_size, settings)


def list_configurations(
    db: Session,
    organization_id: uuid.UUID,
) -> list[IndexingConfiguration]:
    return repositories.list_configurations(db, organization_id)


def get_configuration(
    db: Session,
    organization_id: uuid.UUID,
    configuration_id: uuid.UUID,
) -> IndexingConfiguration:
    configuration = repositories.get_configuration(
        db, organization_id, configuration_id
    )
    if configuration is None:
        raise HTTPException(status_code=404, detail="Indexing configuration not found")
    return configuration


def create_configuration(
    db: Session,
    organization_id: uuid.UUID,
    profile_id: uuid.UUID,
    request: IndexingConfigurationCreate,
) -> IndexingConfiguration:
    settings = get_settings()
    _validate_pair(request.chunk_size, request.chunk_overlap, settings)
    try:
        if request.is_default:
            repositories.clear_default_configuration(db, organization_id)
        configuration = IndexingConfiguration(
            organization_id=organization_id,
            name=request.name,
            description=request.description,
            chunking_strategy=request.chunking_strategy,
            chunk_size=request.chunk_size,
            chunk_overlap=request.chunk_overlap,
            embedding_model=request.embedding_model,
            embedding_dimensions=request.embedding_dimensions,
            preprocessing_version=request.preprocessing_version,
            is_default=request.is_default,
            created_by=profile_id,
        )
        db.add(configuration)
        db.flush()
        if request.is_default:
            sync_document_version_statuses(
                db, organization_id, configuration, settings
            )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The default configuration changed concurrently; retry the request",
        ) from exc
    db.refresh(configuration)
    return configuration


def update_configuration(
    db: Session,
    organization_id: uuid.UUID,
    configuration_id: uuid.UUID,
    request: IndexingConfigurationUpdate,
    settings: Settings,
) -> IndexingConfiguration:
    configuration = get_configuration(db, organization_id, configuration_id)
    values = request.model_dump(exclude_unset=True)
    if "chunk_size" in values or "chunk_overlap" in values:
        _validate_pair(
            values.get("chunk_size", configuration.chunk_size),
            values.get("chunk_overlap", configuration.chunk_overlap),
            settings,
        )
    for field, value in values.items():
        setattr(configuration, field, value)
    try:
        db.flush()
        if configuration.is_default:
            sync_document_version_statuses(
                db, organization_id, configuration, settings
            )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Indexing configuration could not be updated",
        ) from exc
    db.refresh(configuration)
    return configuration


def set_default_configuration(
    db: Session,
    organization_id: uuid.UUID,
    configuration_id: uuid.UUID,
    settings: Settings,
) -> IndexingConfiguration:
    configuration = get_configuration(db, organization_id, configuration_id)
    try:
        repositories.clear_default_configuration(db, organization_id)
        configuration.is_default = True
        db.flush()
        sync_document_version_statuses(db, organization_id, configuration, settings)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The default configuration changed concurrently; retry the request",
        ) from exc
    db.refresh(configuration)
    return configuration
