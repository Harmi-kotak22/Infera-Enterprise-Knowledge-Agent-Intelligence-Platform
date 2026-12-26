from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.conversations.models import (
    Conversation,
    ConversationMessage,
    MessageCitation,
    RagExecution,
    RagExecutionEvidence,
)
from app.modules.documents.authorization import (
    DocumentAccess,
    document_visibility_filter,
)
from app.modules.documents.models import Document, DocumentPermission, DocumentVersion
from app.modules.rag.models import Chunk, IndexingConfiguration, IndexingRun


def get_owned_conversation(
    db: Session,
    access: DocumentAccess,
    conversation_id: uuid.UUID,
    *,
    lock: bool = False,
) -> Conversation | None:
    statement = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.organization_id == access.organization_id,
        Conversation.owner_profile_id == access.profile_id,
    )
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


def list_owned_conversations(
    db: Session,
    access: DocumentAccess,
    *,
    offset: int,
    limit: int,
) -> tuple[list[Conversation], int]:
    filters = (
        Conversation.organization_id == access.organization_id,
        Conversation.owner_profile_id == access.profile_id,
    )
    total = (
        db.scalar(select(func.count()).select_from(Conversation).where(*filters)) or 0
    )
    rows = db.scalars(
        select(Conversation)
        .where(*filters)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return list(rows), total


def list_messages(
    db: Session,
    access: DocumentAccess,
    conversation: Conversation,
    *,
    offset: int,
    limit: int,
) -> tuple[list[ConversationMessage], int]:
    filters = (
        ConversationMessage.organization_id == access.organization_id,
        ConversationMessage.conversation_id == conversation.id,
        ConversationMessage.owner_profile_id == access.profile_id,
    )
    total = (
        db.scalar(select(func.count()).select_from(ConversationMessage).where(*filters))
        or 0
    )
    rows = db.scalars(
        select(ConversationMessage)
        .where(*filters)
        .order_by(ConversationMessage.created_at, ConversationMessage.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return list(rows), total


def list_recent_messages(
    db: Session,
    access: DocumentAccess,
    conversation: Conversation,
    *,
    limit: int,
) -> list[ConversationMessage]:
    if limit <= 0:
        return []
    rows = db.scalars(
        select(ConversationMessage)
        .where(
            ConversationMessage.organization_id == access.organization_id,
            ConversationMessage.conversation_id == conversation.id,
            ConversationMessage.owner_profile_id == access.profile_id,
        )
        .order_by(
            ConversationMessage.created_at.desc(),
            ConversationMessage.id.desc(),
        )
        .limit(limit)
    ).all()
    return list(reversed(rows))


def get_execution_for_request(
    db: Session,
    access: DocumentAccess,
    conversation_id: uuid.UUID,
    request_id: uuid.UUID,
) -> RagExecution | None:
    return db.scalar(
        select(RagExecution).where(
            RagExecution.organization_id == access.organization_id,
            RagExecution.conversation_id == conversation_id,
            RagExecution.owner_profile_id == access.profile_id,
            RagExecution.request_id == request_id,
        )
    )


def is_current_default_configuration(
    db: Session,
    organization_id: uuid.UUID,
    configuration_id: uuid.UUID,
    *,
    lock: bool = False,
) -> bool:
    statement = select(IndexingConfiguration.id).where(
        IndexingConfiguration.organization_id == organization_id,
        IndexingConfiguration.id == configuration_id,
        IndexingConfiguration.is_default.is_(True),
    )
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement) is not None


def accessible_source_rows(
    db: Session,
    access: DocumentAccess,
    chunk_ids: list[uuid.UUID],
    *,
    lock: bool = False,
    require_current_version: bool = False,
) -> list[tuple[Chunk, Document, DocumentVersion, IndexingRun]]:
    if not chunk_ids:
        return []
    statement = (
        select(Chunk, Document, DocumentVersion, IndexingRun)
        .join(
            DocumentVersion,
            (DocumentVersion.id == Chunk.document_version_id)
            & (DocumentVersion.organization_id == Chunk.organization_id),
        )
        .join(
            Document,
            (Document.id == DocumentVersion.document_id)
            & (Document.organization_id == DocumentVersion.organization_id),
        )
        .join(
            IndexingRun,
            (IndexingRun.id == Chunk.indexing_run_id)
            & (IndexingRun.document_version_id == DocumentVersion.id)
            & (IndexingRun.organization_id == Chunk.organization_id),
        )
        .where(
            Chunk.id.in_(chunk_ids),
            Chunk.organization_id == access.organization_id,
            Document.organization_id == access.organization_id,
            DocumentVersion.organization_id == access.organization_id,
            IndexingRun.organization_id == access.organization_id,
            Document.lifecycle_status == "ACTIVE",
            IndexingRun.status == "READY",
            *document_visibility_filter(access),
        )
    )
    if lock:
        statement = statement.with_for_update(
            of=[Chunk, Document, DocumentVersion, IndexingRun]
        )
    if require_current_version:
        statement = statement.where(Document.current_version_id == DocumentVersion.id)
    rows = list(db.execute(statement).all())
    if lock and not access.is_admin:
        source_document_ids = {row[1].id for row in rows}
        if source_document_ids:
            db.scalars(
                select(DocumentPermission)
                .where(
                    DocumentPermission.organization_id == access.organization_id,
                    DocumentPermission.membership_id == access.membership.id,
                    DocumentPermission.document_id.in_(source_document_ids),
                )
                .with_for_update()
            ).all()
            rows = list(db.execute(statement).all())
    return rows


def evidence_for_executions(
    db: Session,
    access: DocumentAccess,
    execution_ids: list[uuid.UUID],
) -> list[RagExecutionEvidence]:
    if not execution_ids:
        return []
    return list(
        db.scalars(
            select(RagExecutionEvidence).where(
                RagExecutionEvidence.organization_id == access.organization_id,
                RagExecutionEvidence.execution_id.in_(execution_ids),
            )
        ).all()
    )


def executions_for_assistant_messages(
    db: Session,
    access: DocumentAccess,
    message_ids: list[uuid.UUID],
) -> list[RagExecution]:
    if not message_ids:
        return []
    return list(
        db.scalars(
            select(RagExecution).where(
                RagExecution.organization_id == access.organization_id,
                RagExecution.owner_profile_id == access.profile_id,
                RagExecution.assistant_message_id.in_(message_ids),
            )
        ).all()
    )


def history_evidence_for_messages(
    db: Session,
    access: DocumentAccess,
    message_ids: list[uuid.UUID],
) -> list[RagExecutionEvidence]:
    executions = executions_for_assistant_messages(db, access, message_ids)
    evidence = evidence_for_executions(
        db, access, [execution.id for execution in executions]
    )
    return [item for item in evidence if item.context_included]


def citations_for_messages(
    db: Session,
    access: DocumentAccess,
    message_ids: list[uuid.UUID],
) -> list[MessageCitation]:
    if not message_ids:
        return []
    return list(
        db.scalars(
            select(MessageCitation).where(
                MessageCitation.organization_id == access.organization_id,
                MessageCitation.assistant_message_id.in_(message_ids),
            )
        ).all()
    )
