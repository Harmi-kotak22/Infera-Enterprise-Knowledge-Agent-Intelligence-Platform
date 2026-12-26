import uuid
from typing import Annotated, NoReturn

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.core.config import Settings, get_settings
from app.modules.conversations.schemas import (
    CitationPage,
    ConversationCreate,
    ConversationDetail,
    ConversationMessageCreate,
    ConversationPage,
    ConversationRead,
    ConversationRename,
    ConversationTurnResponse,
)
from app.modules.conversations.services import (
    ConversationError,
    create_conversation,
    delete_conversation,
    get_conversation,
    get_message_citations,
    list_conversations,
    rename_conversation,
    submit_message,
)
from app.modules.documents.authorization import DocumentAccessContext
from app.modules.identity.dependencies import DatabaseSession

router = APIRouter(
    prefix="/organizations/{organization_id}/conversations",
    tags=["Conversations"],
)


def _raise_http_error(error: ConversationError) -> NoReturn:
    raise HTTPException(
        status_code=error.status_code,
        detail={"code": error.code, "message": error.message},
    ) from error


@router.post("", response_model=ConversationRead, status_code=status.HTTP_201_CREATED)
def create(
    request: ConversationCreate,
    access: DocumentAccessContext,
    db: DatabaseSession,
) -> ConversationRead:
    try:
        return create_conversation(db, access, request)
    except ConversationError as exc:
        _raise_http_error(exc)


@router.get("", response_model=ConversationPage)
def list_own(
    access: DocumentAccessContext,
    db: DatabaseSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ConversationPage:
    return list_conversations(db, access, page=page, page_size=page_size)


@router.get("/{conversation_id}", response_model=ConversationDetail)
def read(
    conversation_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ConversationDetail:
    try:
        return get_conversation(
            db, access, conversation_id, page=page, page_size=page_size
        )
    except ConversationError as exc:
        _raise_http_error(exc)


@router.patch("/{conversation_id}", response_model=ConversationRead)
def rename(
    conversation_id: uuid.UUID,
    request: ConversationRename,
    access: DocumentAccessContext,
    db: DatabaseSession,
) -> ConversationRead:
    try:
        return rename_conversation(db, access, conversation_id, request)
    except ConversationError as exc:
        _raise_http_error(exc)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove(
    conversation_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
) -> Response:
    try:
        delete_conversation(db, access, conversation_id)
    except ConversationError as exc:
        _raise_http_error(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{conversation_id}/messages",
    response_model=ConversationTurnResponse,
)
def send_message(
    conversation_id: uuid.UUID,
    request: ConversationMessageCreate,
    access: DocumentAccessContext,
    db: DatabaseSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> ConversationTurnResponse:
    try:
        return submit_message(db, access, settings, conversation_id, request)
    except ConversationError as exc:
        _raise_http_error(exc)


@router.get(
    "/{conversation_id}/messages/{message_id}/citations",
    response_model=CitationPage,
)
def read_citations(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    access: DocumentAccessContext,
    db: DatabaseSession,
) -> CitationPage:
    try:
        return CitationPage(
            items=get_message_citations(db, access, conversation_id, message_id)
        )
    except ConversationError as exc:
        _raise_http_error(exc)
