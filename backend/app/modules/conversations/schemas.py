import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

AnswerStatus = Literal[
    "ANSWERED",
    "INSUFFICIENT_EVIDENCE",
    "CLARIFICATION_NEEDED",
    "CONFLICTING_EVIDENCE",
]


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, Field(min_length=1, max_length=160)] = "New conversation"

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Conversation title cannot be blank")
        return normalized


class ConversationRename(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, Field(min_length=1, max_length=160)]

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Conversation title cannot be blank")
        return normalized


class ConversationMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: Annotated[str, Field(min_length=1, max_length=20000)]
    request_id: uuid.UUID
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)

    @field_validator("content")
    @classmethod
    def reject_blank_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message cannot be blank")
        return value

    @field_validator("document_ids")
    @classmethod
    def require_unique_documents(
        cls, values: list[uuid.UUID] | None
    ) -> list[uuid.UUID] | None:
        if values is not None and len(values) != len(set(values)):
            raise ValueError("Document IDs must be unique")
        return values


class CitationRead(BaseModel):
    source_id: str
    document_id: uuid.UUID
    document_title: str
    document_version_id: uuid.UUID
    version_number: int
    indexing_run_id: uuid.UUID
    chunk_id: uuid.UUID
    page_numbers: list[int]
    source_spans: list[dict[str, Any]] = Field(default_factory=list)


class ConversationMessageRead(BaseModel):
    id: uuid.UUID
    role: Literal["USER", "ASSISTANT"]
    content: str | None
    status: Literal["PROCESSING", "COMPLETED", "FAILED"]
    answer_status: AnswerStatus | None = None
    created_at: datetime
    completed_at: datetime | None
    citations: list[CitationRead] = Field(default_factory=list)
    content_suppressed: bool = False


class ConversationRead(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime
    last_message_at: datetime | None


class ConversationDetail(ConversationRead):
    messages: list[ConversationMessageRead]
    page: int
    page_size: int
    total_messages: int


class ConversationPage(BaseModel):
    items: list[ConversationRead]
    page: int
    page_size: int
    total: int


class ConversationTurnResponse(BaseModel):
    conversation_id: uuid.UUID
    user_message_id: uuid.UUID
    assistant_message_id: uuid.UUID
    execution_id: uuid.UUID
    status: Literal["COMPLETED", "FAILED"]
    answer_status: AnswerStatus | None
    answer: str | None
    citations: list[CitationRead]
    error_code: str | None = None
    content_suppressed: bool = False


class CitationPage(BaseModel):
    items: list[CitationRead]
