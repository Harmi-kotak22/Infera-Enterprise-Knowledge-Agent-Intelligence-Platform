import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.core.config import Settings, get_settings
from app.modules.documents.authorization import DocumentAccessContext
from app.modules.identity.dependencies import AdminMembership, DatabaseSession
from app.modules.rag.retrieval.query import RetrievalError
from app.modules.rag.retrieval.schemas import (
    SemanticRetrievalRequest,
    SemanticRetrievalResponse,
)
from app.modules.rag.retrieval.services import semantic_retrieve

router = APIRouter(
    prefix="/organizations/{organization_id}/retrieval",
    tags=["Semantic retrieval inspection"],
)


@router.post("/inspect", response_model=SemanticRetrievalResponse)
def inspect_semantic_retrieval(
    organization_id: uuid.UUID,
    request: SemanticRetrievalRequest,
    access: DocumentAccessContext,
    _: AdminMembership,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> SemanticRetrievalResponse:
    if access.organization_id != organization_id:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "ORGANIZATION_ACCESS_DENIED",
                "message": "Active organization administrator membership is required.",
            },
        )
    try:
        return semantic_retrieve(db, access, settings, request)
    except RetrievalError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
