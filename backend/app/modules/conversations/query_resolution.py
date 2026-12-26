from __future__ import annotations

import re
import time
from dataclasses import dataclass

from app.modules.conversations.schemas import ConversationMessageRead

CONTEXT_REFERENCE = re.compile(
    r"\b(?:it|its|they|them|their|those|these|that|there|same)\b|"
    r"^\s*(?i:and\s|also\s|what\s+about\s|how\s+about\s)"
)


@dataclass(frozen=True)
class QueryResolution:
    effective_query: str
    status: str
    ambiguous: bool
    duration_ms: int


def resolve_conversational_query(
    original_question: str,
    recent_messages: list[ConversationMessageRead],
) -> QueryResolution:
    started = time.perf_counter()
    if not CONTEXT_REFERENCE.search(original_question):
        return QueryResolution(
            original_question,
            "STANDALONE",
            False,
            max(0, int((time.perf_counter() - started) * 1000)),
        )

    latest_assistant = (
        recent_messages[-1]
        if recent_messages and recent_messages[-1].role == "ASSISTANT"
        else None
    )
    latest_user = None
    if latest_assistant is not None:
        latest_user = next(
            (
                message
                for message in reversed(recent_messages[:-1])
                if message.role == "USER"
            ),
            None,
        )
    if (
        latest_user is None
        or latest_assistant is None
        or latest_assistant.content_suppressed
        or not latest_assistant.content
    ):
        return QueryResolution(
            original_question,
            "CLARIFICATION_REQUIRED",
            True,
            max(0, int((time.perf_counter() - started) * 1000)),
        )

    cited_documents = {
        citation.document_id: citation.document_title
        for citation in latest_assistant.citations
    }
    if len(cited_documents) > 1:
        return QueryResolution(
            original_question,
            "CLARIFICATION_REQUIRED",
            True,
            max(0, int((time.perf_counter() - started) * 1000)),
        )

    prefix = ""
    if cited_documents:
        document_title = next(iter(cited_documents.values()))
        prefix = f"Regarding the document {document_title}. "
    effective = (
        f"{prefix}Previous question: {latest_user.content}\n"
        f"Previous answer: {latest_assistant.content}\n"
        f"Follow-up question: {original_question}"
    )
    return QueryResolution(
        effective,
        "RESOLVED_FROM_RECENT_AUTHORIZED_TURN",
        False,
        max(0, int((time.perf_counter() - started) * 1000)),
    )
