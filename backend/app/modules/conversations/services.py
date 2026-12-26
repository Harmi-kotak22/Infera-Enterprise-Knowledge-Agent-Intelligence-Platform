from __future__ import annotations

import re
import time
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.conversations import repositories
from app.modules.conversations.context import build_generation_context
from app.modules.conversations.generation import (
    InvalidGenerationResponse,
    StructuredAnswer,
    parse_and_validate_answer,
)
from app.modules.conversations.models import (
    Conversation,
    ConversationMessage,
    MessageCitation,
    RagExecution,
    RagExecutionEvidence,
)
from app.modules.conversations.prompt import (
    PROMPT_TEMPLATE_VERSION,
    SYSTEM_INSTRUCTION,
)
from app.modules.conversations.providers import (
    GenerationError,
    GenerationResult,
    get_llm_provider,
)
from app.modules.conversations.query_resolution import resolve_conversational_query
from app.modules.conversations.schemas import (
    CitationRead,
    ConversationCreate,
    ConversationDetail,
    ConversationMessageCreate,
    ConversationMessageRead,
    ConversationPage,
    ConversationRead,
    ConversationRename,
    ConversationTurnResponse,
)
from app.modules.documents.authorization import DocumentAccess
from app.modules.identity.models import Membership
from app.modules.rag.retrieval.query import RetrievalError
from app.modules.rag.retrieval.schemas import (
    RetrievedChunk,
    SemanticRetrievalRequest,
)
from app.modules.rag.retrieval.services import semantic_retrieve


class ConversationError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _read_conversation(conversation: Conversation) -> ConversationRead:
    return ConversationRead(
        id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        last_message_at=conversation.last_message_at,
    )


def create_conversation(
    db: Session,
    access: DocumentAccess,
    request: ConversationCreate,
) -> ConversationRead:
    conversation = Conversation(
        organization_id=access.organization_id,
        owner_profile_id=access.profile_id,
        title=request.title,
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return _read_conversation(conversation)


def list_conversations(
    db: Session,
    access: DocumentAccess,
    *,
    page: int,
    page_size: int,
) -> ConversationPage:
    conversations, total = repositories.list_owned_conversations(
        db,
        access,
        offset=(page - 1) * page_size,
        limit=page_size,
    )
    return ConversationPage(
        items=[_read_conversation(item) for item in conversations],
        page=page,
        page_size=page_size,
        total=total,
    )


def _get_conversation(
    db: Session,
    access: DocumentAccess,
    conversation_id: uuid.UUID,
    *,
    lock: bool = False,
) -> Conversation:
    conversation = repositories.get_owned_conversation(
        db, access, conversation_id, lock=lock
    )
    if conversation is None:
        raise ConversationError(
            "CONVERSATION_NOT_FOUND",
            "Conversation was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return conversation


def _validated_access(
    db: Session,
    access: DocumentAccess,
    *,
    lock: bool = False,
) -> DocumentAccess:
    statement = select(Membership).where(
        Membership.id == access.membership.id,
        Membership.organization_id == access.organization_id,
        Membership.profile_id == access.profile_id,
        Membership.is_active.is_(True),
    )
    if lock:
        statement = statement.with_for_update()
    statement = statement.execution_options(populate_existing=True)
    membership = db.scalar(statement)
    if membership is None or membership.role != access.membership.role:
        raise ConversationError(
            "ORGANIZATION_ACCESS_CHANGED",
            "Active organization membership is required.",
            status_code=403,
        )
    return DocumentAccess(
        organization_id=access.organization_id,
        profile_id=access.profile_id,
        membership=membership,
    )


def _serialize_messages(
    db: Session,
    access: DocumentAccess,
    messages: list[ConversationMessage],
) -> list[ConversationMessageRead]:
    assistant_ids = [message.id for message in messages if message.role == "ASSISTANT"]
    executions = repositories.executions_for_assistant_messages(
        db, access, assistant_ids
    )
    execution_by_message = {
        execution.assistant_message_id: execution for execution in executions
    }
    execution_ids = [execution.id for execution in executions]
    evidence = repositories.evidence_for_executions(db, access, execution_ids)
    evidence_by_execution: dict[uuid.UUID, list[RagExecutionEvidence]] = {}
    for item in evidence:
        evidence_by_execution.setdefault(item.execution_id, []).append(item)

    source_chunk_ids = [
        item.source_chunk_id
        for item in evidence
        if item.context_included and item.source_chunk_id is not None
    ]
    source_rows = repositories.accessible_source_rows(db, access, source_chunk_ids)
    source_by_chunk = {row[0].id: row for row in source_rows}

    citation_rows = repositories.citations_for_messages(db, access, assistant_ids)
    citation_by_message: dict[uuid.UUID, list[MessageCitation]] = {}
    for citation in citation_rows:
        citation_by_message.setdefault(citation.assistant_message_id, []).append(
            citation
        )
    evidence_by_id = {item.id: item for item in evidence}

    serialized: list[ConversationMessageRead] = []
    for message in messages:
        execution = execution_by_message.get(message.id)
        dependencies = evidence_by_execution.get(execution.id, []) if execution else []
        context_dependencies = [item for item in dependencies if item.context_included]
        suppressed = any(
            item.source_chunk_id is None or item.source_chunk_id not in source_by_chunk
            for item in context_dependencies
        )
        if suppressed and message.content:
            message.content = ""
            message.answer_status = None
            db.execute(
                delete(MessageCitation).where(
                    MessageCitation.organization_id == access.organization_id,
                    MessageCitation.assistant_message_id == message.id,
                )
            )
        citations: list[CitationRead] = []
        if not suppressed:
            for citation in citation_by_message.get(message.id, []):
                item = evidence_by_id.get(citation.evidence_id)
                if item is None or item.source_chunk_id is None:
                    continue
                source = source_by_chunk.get(item.source_chunk_id)
                if source is None:
                    continue
                chunk, document, version, run = source
                citations.append(
                    CitationRead(
                        source_id=citation.source_id,
                        document_id=document.id,
                        document_title=document.title,
                        document_version_id=version.id,
                        version_number=version.version_number,
                        indexing_run_id=run.id,
                        chunk_id=chunk.id,
                        page_numbers=item.source_page_numbers,
                        source_spans=chunk.source_spans,
                    )
                )
        serialized.append(
            ConversationMessageRead(
                id=message.id,
                role=message.role,
                content=None if suppressed else message.content,
                status=message.status,
                answer_status=message.answer_status,
                created_at=message.created_at,
                completed_at=message.completed_at,
                citations=citations,
                content_suppressed=suppressed,
            )
        )
    return serialized


def get_conversation(
    db: Session,
    access: DocumentAccess,
    conversation_id: uuid.UUID,
    *,
    page: int,
    page_size: int,
) -> ConversationDetail:
    conversation = _get_conversation(db, access, conversation_id)
    messages, total = repositories.list_messages(
        db,
        access,
        conversation,
        offset=(page - 1) * page_size,
        limit=page_size,
    )
    response_messages = _serialize_messages(db, access, messages)
    db.commit()
    return ConversationDetail(
        **_read_conversation(conversation).model_dump(),
        messages=response_messages,
        page=page,
        page_size=page_size,
        total_messages=total,
    )


def get_message_citations(
    db: Session,
    access: DocumentAccess,
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
) -> list[CitationRead]:
    conversation = _get_conversation(db, access, conversation_id)
    message = db.scalar(
        select(ConversationMessage).where(
            ConversationMessage.id == message_id,
            ConversationMessage.organization_id == access.organization_id,
            ConversationMessage.conversation_id == conversation.id,
            ConversationMessage.owner_profile_id == access.profile_id,
            ConversationMessage.role == "ASSISTANT",
        )
    )
    if message is None:
        raise ConversationError(
            "MESSAGE_NOT_FOUND",
            "Message was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    result = _serialize_messages(db, access, [message])[0]
    db.commit()
    return result.citations


def rename_conversation(
    db: Session,
    access: DocumentAccess,
    conversation_id: uuid.UUID,
    request: ConversationRename,
) -> ConversationRead:
    conversation = _get_conversation(db, access, conversation_id, lock=True)
    conversation.title = request.title
    conversation.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(conversation)
    return _read_conversation(conversation)


def delete_conversation(
    db: Session,
    access: DocumentAccess,
    conversation_id: uuid.UUID,
) -> None:
    conversation = _get_conversation(db, access, conversation_id, lock=True)
    db.delete(conversation)
    db.commit()


def _load_recent_history(
    db: Session,
    access: DocumentAccess,
    conversation: Conversation,
    limit: int,
) -> list[ConversationMessageRead]:
    if limit <= 0:
        return []
    messages = repositories.list_recent_messages(db, access, conversation, limit=limit)
    return _serialize_messages(db, access, messages)


def _citation_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "answer_text": {"type": "string"},
            "answer_status": {
                "type": "string",
                "enum": [
                    "ANSWERED",
                    "INSUFFICIENT_EVIDENCE",
                    "CLARIFICATION_NEEDED",
                    "CONFLICTING_EVIDENCE",
                ],
            },
            "source_ids": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["answer_text", "answer_status", "source_ids"],
    }


def _generate_validated(
    settings: Settings,
    prompt: str,
    source_ids: set[str],
) -> tuple[StructuredAnswer, GenerationResult, int, int]:
    provider = get_llm_provider(settings)
    total_latency = 0
    input_tokens = 0
    output_tokens = 0
    total_tokens = 0
    have_input_usage = True
    have_output_usage = True
    have_total_usage = True
    for attempt in range(2):
        retry_prompt = prompt
        if attempt:
            retry_prompt += (
                "\nThe prior response failed schema or citation validation. "
                "Return a new valid JSON object, cite only supplied source IDs, "
                "and make inline citations exactly match source_ids."
            )
        result = provider.generate(
            system_instruction=SYSTEM_INSTRUCTION,
            prompt=retry_prompt,
            response_schema=_citation_schema(),
        )
        total_latency += result.latency_ms
        if result.input_tokens is None:
            have_input_usage = False
        else:
            input_tokens += result.input_tokens
        if result.output_tokens is None:
            have_output_usage = False
        else:
            output_tokens += result.output_tokens
        if result.total_tokens is None:
            have_total_usage = False
        else:
            total_tokens += result.total_tokens
        try:
            answer = parse_and_validate_answer(result, source_ids)
            return (
                answer,
                GenerationResult(
                    text=result.text,
                    provider=result.provider,
                    model=result.model,
                    finish_reason=result.finish_reason,
                    input_tokens=input_tokens if have_input_usage else None,
                    output_tokens=output_tokens if have_output_usage else None,
                    total_tokens=(total_tokens if have_total_usage else None),
                    latency_ms=total_latency,
                ),
                attempt,
                total_latency,
            )
        except InvalidGenerationResponse:
            if attempt == 1:
                raise ConversationError(
                    "INVALID_GENERATION_RESPONSE",
                    "The answer could not be validated. Please try again.",
                    status_code=502,
                )
    raise ConversationError(
        "INVALID_GENERATION_RESPONSE",
        "The answer could not be validated. Please try again.",
        status_code=502,
    )


def _answer_response(
    execution: RagExecution,
    user_message: ConversationMessage,
    assistant_message: ConversationMessage,
    *,
    content: str | None,
    citations: list[CitationRead],
    content_suppressed: bool = False,
) -> ConversationTurnResponse:
    return ConversationTurnResponse(
        conversation_id=execution.conversation_id,
        user_message_id=user_message.id,
        assistant_message_id=assistant_message.id,
        execution_id=execution.id,
        status=execution.status,
        answer_status=execution.outcome,
        answer=content,
        citations=[] if content_suppressed else citations,
        content_suppressed=content_suppressed,
        error_code=execution.error_code,
    )


def _find_existing_response(
    db: Session,
    access: DocumentAccess,
    execution: RagExecution,
) -> ConversationTurnResponse:
    user_message = db.get(ConversationMessage, execution.user_message_id)
    assistant_message = (
        db.get(ConversationMessage, execution.assistant_message_id)
        if execution.assistant_message_id
        else None
    )
    if user_message is None or assistant_message is None:
        raise ConversationError(
            "REQUEST_STATE_UNAVAILABLE",
            "The previous message request is unavailable.",
            status_code=503,
        )
    serialized = _serialize_messages(db, access, [assistant_message])[0]
    db.commit()
    return _answer_response(
        execution,
        user_message,
        assistant_message,
        content=serialized.content,
        citations=serialized.citations,
        content_suppressed=serialized.content_suppressed,
    )


def _mark_failed(
    db: Session,
    execution_id: uuid.UUID,
    error_code: str,
    total_started: float,
) -> None:
    db.rollback()
    execution = db.get(RagExecution, execution_id)
    if execution is None:
        db.rollback()
        return
    if execution.status != "PROCESSING":
        db.rollback()
        return
    execution.status = "FAILED"
    execution.error_code = error_code
    if error_code in {
        "DOCUMENT_ACCESS_CHANGED",
        "ORGANIZATION_ACCESS_CHANGED",
        "CONVERSATION_ACCESS_CHANGED",
        "CONVERSATION_CONTEXT_CHANGED",
        "MESSAGE_REQUEST_SUPERSEDED",
    }:
        execution.effective_query = None
    execution.total_duration_ms = max(
        0, int((time.perf_counter() - total_started) * 1000)
    )
    execution.completed_at = datetime.now(UTC)
    for message_id in (execution.user_message_id, execution.assistant_message_id):
        if message_id:
            message = db.get(ConversationMessage, message_id)
            if message:
                message.status = "FAILED"
                if message.role == "ASSISTANT":
                    message.content = ""
                    message.answer_status = None
                message.completed_at = execution.completed_at
    db.commit()


def _save_turn(
    db: Session,
    access: DocumentAccess,
    conversation: Conversation,
    execution: RagExecution,
    user_message: ConversationMessage,
    assistant_message: ConversationMessage,
    *,
    answer_text: str,
    answer_status: str,
    retrieved: list[RetrievedChunk],
    included_source_ids: dict[uuid.UUID, str],
    history_dependencies: list[RagExecutionEvidence],
    citations: list[CitationRead],
    total_started: float,
) -> ConversationTurnResponse:
    current_conversation = repositories.get_owned_conversation(
        db, access, conversation.id, lock=True
    )
    if current_conversation is None:
        db.rollback()
        raise ConversationError(
            "CONVERSATION_ACCESS_CHANGED",
            "Conversation access changed while the answer was being prepared.",
            status_code=409,
        )
    conversation = current_conversation
    current_execution = db.scalar(
        select(RagExecution)
        .where(
            RagExecution.id == execution.id,
            RagExecution.organization_id == access.organization_id,
            RagExecution.conversation_id == conversation.id,
            RagExecution.owner_profile_id == access.profile_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if current_execution is None or current_execution.status != "PROCESSING":
        db.rollback()
        raise ConversationError(
            "MESSAGE_REQUEST_SUPERSEDED",
            "This message request is no longer active.",
            status_code=409,
        )
    execution = current_execution
    access = _validated_access(db, access, lock=True)
    selected_chunk_ids = set(included_source_ids)
    if (
        selected_chunk_ids
        and execution.configuration_id_snapshot is not None
        and not repositories.is_current_default_configuration(
            db,
            access.organization_id,
            execution.configuration_id_snapshot,
            lock=True,
        )
    ):
        db.rollback()
        raise ConversationError(
            "INDEXING_CONFIGURATION_CHANGED",
            "The organization's default indexing configuration changed during processing.",
            status_code=409,
        )
    live_rows = repositories.accessible_source_rows(
        db,
        access,
        [chunk.chunk_id for chunk in retrieved if chunk.chunk_id in selected_chunk_ids],
        lock=True,
        require_current_version=True,
    )
    history_chunk_ids = {
        item.source_chunk_id
        for item in history_dependencies
        if item.source_chunk_id is not None
    } - selected_chunk_ids
    live_history_rows = repositories.accessible_source_rows(
        db,
        access,
        list(history_chunk_ids),
        lock=True,
    )
    if (
        len(live_rows) != len(selected_chunk_ids)
        or len(live_history_rows) != len(history_chunk_ids)
        or any(item.source_chunk_id is None for item in history_dependencies)
    ):
        db.rollback()
        raise ConversationError(
            "DOCUMENT_ACCESS_CHANGED",
            "Document access changed while the answer was being prepared.",
            status_code=409,
        )
    live_sources = {row[0].id: row for row in live_rows}
    live_sources.update({row[0].id: row for row in live_history_rows})
    authorized_citations: list[CitationRead] = []
    for citation in citations:
        source = live_sources.get(citation.chunk_id)
        if source is None:
            db.rollback()
            raise ConversationError(
                "DOCUMENT_ACCESS_CHANGED",
                "Document access changed while the answer was being prepared.",
                status_code=409,
            )
        chunk, document, version, run = source
        authorized_citations.append(
            citation.model_copy(
                update={
                    "document_id": document.id,
                    "document_title": document.title,
                    "document_version_id": version.id,
                    "version_number": version.version_number,
                    "indexing_run_id": run.id,
                    "chunk_id": chunk.id,
                    "source_spans": chunk.source_spans,
                }
            )
        )
    execution.status = "COMPLETED"
    execution.outcome = answer_status
    execution.total_duration_ms = max(
        0, int((time.perf_counter() - total_started) * 1000)
    )
    execution.completed_at = datetime.now(UTC)
    user_message.status = "COMPLETED"
    user_message.completed_at = execution.completed_at
    assistant_message.content = answer_text
    assistant_message.status = "COMPLETED"
    assistant_message.answer_status = answer_status
    assistant_message.completed_at = execution.completed_at
    conversation.last_message_at = execution.completed_at
    conversation.updated_at = execution.completed_at
    if conversation.title == "New conversation":
        conversation.title = re.sub(r"\s+", " ", user_message.content).strip()[:157]
        if len(user_message.content) > 157:
            conversation.title += "..."

    evidence_by_id: dict[str, RagExecutionEvidence] = {}
    context_included = set(included_source_ids)
    for rank, chunk in enumerate(retrieved, start=1):
        source_id = included_source_ids.get(chunk.chunk_id, f"RETRIEVED_{rank}")
        evidence = RagExecutionEvidence(
            organization_id=access.organization_id,
            execution_id=execution.id,
            source_id=source_id,
            source_chunk_id=chunk.chunk_id,
            source_organization_id=access.organization_id,
            source_chunk_id_snapshot=chunk.chunk_id,
            source_document_id_snapshot=chunk.document_id,
            source_document_version_id_snapshot=chunk.document_version_id,
            source_indexing_run_id_snapshot=chunk.indexing_run_id,
            rank=chunk.rank,
            cosine_similarity=chunk.cosine_similarity,
            source_page_numbers=chunk.source_page_numbers,
            context_included=chunk.chunk_id in context_included,
        )
        db.add(evidence)
        evidence_by_id[source_id] = evidence
    for history_rank, item in enumerate(history_dependencies, start=1):
        if item.source_chunk_id is None:
            continue
        source_id = f"HISTORY_{history_rank}"
        history_evidence = RagExecutionEvidence(
            organization_id=access.organization_id,
            execution_id=execution.id,
            source_id=source_id,
            source_chunk_id=item.source_chunk_id,
            source_organization_id=access.organization_id,
            source_chunk_id_snapshot=item.source_chunk_id_snapshot,
            source_document_id_snapshot=item.source_document_id_snapshot,
            source_document_version_id_snapshot=(
                item.source_document_version_id_snapshot
            ),
            source_indexing_run_id_snapshot=item.source_indexing_run_id_snapshot,
            rank=item.rank,
            cosine_similarity=item.cosine_similarity,
            source_page_numbers=item.source_page_numbers,
            context_included=True,
            history_dependency=True,
        )
        db.add(history_evidence)
    db.flush()
    citations_by_source = {
        citation.source_id: citation for citation in authorized_citations
    }
    for source_id in citations_by_source:
        evidence = evidence_by_id.get(source_id)
        if evidence is None:
            db.rollback()
            raise ConversationError(
                "INVALID_GENERATION_RESPONSE",
                "The answer contained an unsupported citation.",
                status_code=502,
            )
        db.add(
            MessageCitation(
                organization_id=access.organization_id,
                conversation_id=conversation.id,
                owner_profile_id=access.profile_id,
                assistant_message_id=assistant_message.id,
                execution_id=execution.id,
                evidence_id=evidence.id,
                source_id=source_id,
            )
        )
    db.commit()
    return _answer_response(
        execution,
        user_message,
        assistant_message,
        content=answer_text,
        citations=list(citations_by_source.values()),
    )


def _citation_reads(
    answer: StructuredAnswer,
    source_id_to_chunk: dict[str, RetrievedChunk],
) -> list[CitationRead]:
    return [
        CitationRead(
            source_id=source_id,
            document_id=source_id_to_chunk[source_id].document_id,
            document_title=source_id_to_chunk[source_id].document_title,
            document_version_id=source_id_to_chunk[source_id].document_version_id,
            version_number=source_id_to_chunk[source_id].version_number,
            indexing_run_id=source_id_to_chunk[source_id].indexing_run_id,
            chunk_id=source_id_to_chunk[source_id].chunk_id,
            page_numbers=source_id_to_chunk[source_id].source_page_numbers,
            source_spans=source_id_to_chunk[source_id].source_spans,
        )
        for source_id in answer.source_ids
    ]


def submit_message(
    db: Session,
    access: DocumentAccess,
    settings: Settings,
    conversation_id: uuid.UUID,
    request: ConversationMessageCreate,
) -> ConversationTurnResponse:
    total_started = time.perf_counter()
    if len(request.content) > settings.RAG_MAX_MESSAGE_CHARACTERS:
        raise ConversationError(
            "MESSAGE_TOO_LONG",
            "Message exceeds the configured character limit.",
            status_code=422,
        )

    conversation = _get_conversation(db, access, conversation_id, lock=True)
    now = datetime.now(UTC)
    processing_rows = list(
        db.scalars(
            select(RagExecution)
            .where(
                RagExecution.organization_id == access.organization_id,
                RagExecution.conversation_id == conversation.id,
                RagExecution.owner_profile_id == access.profile_id,
                RagExecution.status == "PROCESSING",
            )
            .with_for_update()
        ).all()
    )
    stale_after_seconds = max(
        900,
        int(
            settings.RAG_LLM_REQUEST_TIMEOUT_SECONDS
            * (settings.RAG_LLM_MAX_RETRIES + 1)
            * 2
            + 60
        ),
    )
    stale_before = now - timedelta(seconds=stale_after_seconds)
    active_processing = False
    for pending in processing_rows:
        if pending.created_at < stale_before:
            pending.status = "FAILED"
            pending.error_code = "PROCESSING_INTERRUPTED"
            pending.completed_at = now
            pending.total_duration_ms = max(
                0, int((now - pending.created_at).total_seconds() * 1000)
            )
            for message_id in (
                pending.user_message_id,
                pending.assistant_message_id,
            ):
                if message_id:
                    pending_message = db.get(ConversationMessage, message_id)
                    if pending_message is not None:
                        pending_message.status = "FAILED"
                        pending_message.completed_at = now
                        if pending_message.role == "ASSISTANT":
                            pending_message.content = ""
                            pending_message.answer_status = None
        else:
            active_processing = True
    existing = repositories.get_execution_for_request(
        db, access, conversation.id, request.request_id
    )
    if existing is not None:
        if existing.status == "PROCESSING":
            db.commit()
            raise ConversationError(
                "MESSAGE_ALREADY_PROCESSING",
                "A message with this request identifier is already processing.",
                status_code=409,
            )
        return _find_existing_response(db, access, existing)
    if active_processing:
        db.commit()
        raise ConversationError(
            "CONVERSATION_MESSAGE_PROCESSING",
            "Another message in this conversation is still processing.",
            status_code=409,
        )

    history = _load_recent_history(
        db,
        access,
        conversation,
        settings.RAG_CONVERSATION_HISTORY_MESSAGES,
    )
    now = datetime.now(UTC)
    user_message = ConversationMessage(
        organization_id=access.organization_id,
        conversation_id=conversation.id,
        owner_profile_id=access.profile_id,
        role="USER",
        content=request.content,
        status="PROCESSING",
        request_id=request.request_id,
    )
    assistant_message = ConversationMessage(
        organization_id=access.organization_id,
        conversation_id=conversation.id,
        owner_profile_id=access.profile_id,
        role="ASSISTANT",
        content="",
        status="PROCESSING",
    )
    db.add_all([user_message, assistant_message])
    db.flush()
    execution = RagExecution(
        organization_id=access.organization_id,
        conversation_id=conversation.id,
        owner_profile_id=access.profile_id,
        user_message_id=user_message.id,
        assistant_message_id=assistant_message.id,
        request_id=request.request_id,
        status="PROCESSING",
        top_k=5,
    )
    db.add(execution)
    conversation.updated_at = now
    conversation.last_message_at = now
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConversationError(
            "DUPLICATE_MESSAGE_REQUEST",
            "A message with this request identifier already exists.",
            status_code=409,
        ) from exc

    retrieved: list[RetrievedChunk] = []
    included_source_ids: dict[uuid.UUID, str] = {}
    history_dependencies: list[RagExecutionEvidence] = []
    try:
        resolution = resolve_conversational_query(request.content, history)
        execution.query_resolution = {
            "status": resolution.status,
            "rewritten": resolution.effective_query != request.content,
            "ambiguous": resolution.ambiguous,
        }
        execution.query_resolution_duration_ms = resolution.duration_ms
        execution.effective_query = resolution.effective_query
        if resolution.ambiguous:
            response_text = (
                "Could you clarify what you are referring to so I can search "
                "the right information?"
            )
            execution.retrieved_count = 0
            return _save_turn(
                db,
                access,
                conversation,
                execution,
                user_message,
                assistant_message,
                answer_text=response_text,
                answer_status="CLARIFICATION_NEEDED",
                retrieved=[],
                included_source_ids={},
                history_dependencies=[],
                citations=[],
                total_started=total_started,
            )

        retrieval_started = time.perf_counter()
        retrieval_request = SemanticRetrievalRequest(
            query=resolution.effective_query,
            top_k=5,
            document_ids=request.document_ids,
        )
        retrieval = semantic_retrieve(db, access, settings, retrieval_request)
        retrieved = retrieval.results
        execution.retrieval_duration_ms = max(
            0, int((time.perf_counter() - retrieval_started) * 1000)
        )
        execution.query_embedding_duration_ms = retrieval.query_embedding_duration_ms
        execution.database_retrieval_duration_ms = (
            retrieval.database_retrieval_duration_ms
        )
        execution.retrieved_count = len(retrieved)
        execution.retrieval_strategy = retrieval.effective_options.search_mode
        execution.retrieval_options = retrieval.effective_options.model_dump(
            mode="json"
        )
        execution.configuration_id_snapshot = (
            retrieval.effective_options.configuration_id
        )
        execution.configuration_name_snapshot = (
            retrieval.effective_options.configuration_name
        )
        if not repositories.is_current_default_configuration(
            db,
            access.organization_id,
            retrieval.effective_options.configuration_id,
        ):
            raise ConversationError(
                "INDEXING_CONFIGURATION_CHANGED",
                "The organization's default indexing configuration changed during processing.",
                status_code=409,
            )
        if retrieved:
            execution.embedding_model = retrieved[0].embedding_model
            execution.embedding_model_revision = retrieved[0].model_revision
            execution.embedding_dimensions = retrieved[0].embedding_dimensions
            execution.tokenizer_revision = retrieved[0].tokenizer_revision

        if not retrieved:
            return _save_turn(
                db,
                access,
                conversation,
                execution,
                user_message,
                assistant_message,
                answer_text=(
                    "I couldn't find authorized indexed evidence to answer that "
                    "question."
                ),
                answer_status="INSUFFICIENT_EVIDENCE",
                retrieved=[],
                included_source_ids={},
                history_dependencies=[],
                citations=[],
                total_started=total_started,
            )

        context_started = time.perf_counter()
        access = _validated_access(db, access)
        if not repositories.is_current_default_configuration(
            db,
            access.organization_id,
            retrieval.effective_options.configuration_id,
        ):
            raise ConversationError(
                "INDEXING_CONFIGURATION_CHANGED",
                "The organization's default indexing configuration changed during processing.",
                status_code=409,
            )
        source_rows = repositories.accessible_source_rows(
            db,
            access,
            [chunk.chunk_id for chunk in retrieved],
            require_current_version=True,
        )
        if {row[0].id for row in source_rows} != {
            chunk.chunk_id for chunk in retrieved
        }:
            raise ConversationError(
                "DOCUMENT_ACCESS_CHANGED",
                "Document access changed while the answer was being prepared.",
                status_code=409,
            )
        db.commit()

        current_history = _load_recent_history(
            db,
            access,
            conversation,
            settings.RAG_CONVERSATION_HISTORY_MESSAGES,
        )
        prior_history = current_history[:-2] if len(current_history) >= 2 else []
        current_resolution = resolve_conversational_query(
            request.content,
            prior_history,
        )
        if current_resolution.ambiguous or (
            current_resolution.effective_query != resolution.effective_query
        ):
            raise ConversationError(
                "CONVERSATION_CONTEXT_CHANGED",
                "Conversation context changed during processing. Please retry.",
                status_code=409,
            )
        prompt_history = [
            {
                "role": item.role.lower(),
                "content": re.sub(
                    r"\[SOURCE_[1-9]\d*\]",
                    "[PRIOR_CITATION]",
                    item.content or "",
                ),
            }
            for item in prior_history
            if item.content and not item.content_suppressed
        ]
        context = build_generation_context(
            settings,
            original_question=request.content,
            retrieval_query=resolution.effective_query,
            history=prompt_history,
            retrieved=retrieved,
        )
        execution.context_duration_ms = max(
            0, int((time.perf_counter() - context_started) * 1000)
        )
        execution.context_token_estimate = context.token_estimate
        execution.context_token_count_is_estimate = True
        execution.context_chunk_count = len(context.evidence)
        included_source_ids = {
            item.chunk.chunk_id: item.source_id for item in context.evidence
        }
        if not context.evidence:
            return _save_turn(
                db,
                access,
                conversation,
                execution,
                user_message,
                assistant_message,
                answer_text=(
                    "I found related material, but it does not fit the safe "
                    "context budget needed to answer reliably."
                ),
                answer_status="INSUFFICIENT_EVIDENCE",
                retrieved=retrieved,
                included_source_ids={},
                history_dependencies=[],
                citations=[],
                total_started=total_started,
            )

        pre_generation_sources = repositories.accessible_source_rows(
            db,
            access,
            list(included_source_ids),
            require_current_version=True,
        )
        if len(pre_generation_sources) != len(included_source_ids):
            raise ConversationError(
                "DOCUMENT_ACCESS_CHANGED",
                "Document access changed while the answer was being prepared.",
                status_code=409,
            )
        if not repositories.is_current_default_configuration(
            db,
            access.organization_id,
            retrieval.effective_options.configuration_id,
        ):
            raise ConversationError(
                "INDEXING_CONFIGURATION_CHANGED",
                "The organization's default indexing configuration changed during processing.",
                status_code=409,
            )
        access = _validated_access(db, access)
        latest_history = _load_recent_history(
            db,
            access,
            conversation,
            settings.RAG_CONVERSATION_HISTORY_MESSAGES,
        )
        latest_history = latest_history[:-2] if len(latest_history) >= 2 else []
        latest_prompt_history = [
            {
                "role": item.role.lower(),
                "content": re.sub(
                    r"\[SOURCE_[1-9]\d*\]",
                    "[PRIOR_CITATION]",
                    item.content or "",
                ),
            }
            for item in latest_history
            if item.content and not item.content_suppressed
        ]
        if latest_prompt_history != prompt_history:
            raise ConversationError(
                "CONVERSATION_CONTEXT_CHANGED",
                "Conversation context changed during processing. Please retry.",
                status_code=409,
            )
        db.commit()
        included_history_message_ids = [
            item.id
            for item in prior_history
            if item.role == "ASSISTANT" and item.content and not item.content_suppressed
        ]
        history_dependencies = repositories.history_evidence_for_messages(
            db, access, included_history_message_ids
        )
        history_chunk_ids = {
            item.source_chunk_id
            for item in history_dependencies
            if item.source_chunk_id is not None
        }
        history_live_rows = repositories.accessible_source_rows(
            db, access, list(history_chunk_ids)
        )
        if len(history_live_rows) != len(history_chunk_ids) or any(
            item.source_chunk_id is None for item in history_dependencies
        ):
            raise ConversationError(
                "DOCUMENT_ACCESS_CHANGED",
                "Conversation evidence access changed during processing.",
                status_code=409,
            )
        execution.context_chunk_count = len(context.evidence) + len(
            history_dependencies
        )
        execution.context_duration_ms = max(
            0, int((time.perf_counter() - context_started) * 1000)
        )
        db.commit()

        generation_started = time.perf_counter()
        execution.provider = settings.RAG_LLM_PROVIDER
        execution.prompt_template_version = PROMPT_TEMPLATE_VERSION
        execution.generation_options = {
            "provider": settings.RAG_LLM_PROVIDER,
            "model": settings.RAG_LLM_MODEL,
            "temperature": settings.RAG_LLM_TEMPERATURE,
            "max_output_tokens": settings.RAG_LLM_MAX_OUTPUT_TOKENS,
            "request_timeout_seconds": settings.RAG_LLM_REQUEST_TIMEOUT_SECONDS,
            "max_transient_retries": settings.RAG_LLM_MAX_RETRIES,
        }
        db.commit()
        answer, generation_result, validation_retries, generation_duration = (
            _generate_validated(
                settings,
                context.prompt,
                {item.source_id for item in context.evidence},
            )
        )
        execution.generation_duration_ms = generation_duration
        execution.validation_duration_ms = max(
            0,
            int((time.perf_counter() - generation_started) * 1000)
            - generation_duration,
        )
        execution.provider = generation_result.provider
        execution.model_name = generation_result.model
        execution.finish_reason = generation_result.finish_reason
        execution.input_tokens = generation_result.input_tokens
        execution.output_tokens = generation_result.output_tokens
        execution.total_tokens = generation_result.total_tokens
        execution.query_resolution = {
            **execution.query_resolution,
            "validation_retries": validation_retries,
        }

        chunks_by_source = {item.source_id: item.chunk for item in context.evidence}
        citations = _citation_reads(answer, chunks_by_source)
        return _save_turn(
            db,
            access,
            conversation,
            execution,
            user_message,
            assistant_message,
            answer_text=answer.answer_text,
            answer_status=answer.answer_status,
            retrieved=retrieved,
            included_source_ids=included_source_ids,
            history_dependencies=history_dependencies,
            citations=citations,
            total_started=total_started,
        )
    except RetrievalError as exc:
        _mark_failed(db, execution.id, exc.code, total_started)
        raise ConversationError(
            exc.code, exc.message, status_code=exc.status_code
        ) from exc
    except GenerationError as exc:
        _mark_failed(db, execution.id, exc.code, total_started)
        raise ConversationError(
            exc.code, exc.message, status_code=exc.status_code
        ) from exc
    except ConversationError as exc:
        _mark_failed(db, execution.id, exc.code, total_started)
        raise
    except SQLAlchemyError as exc:
        _mark_failed(db, execution.id, "CONVERSATION_STORAGE_FAILED", total_started)
        raise ConversationError(
            "CONVERSATION_STORAGE_FAILED",
            "The conversation could not be saved.",
            status_code=503,
        ) from exc
