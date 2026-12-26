from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.modules.conversations.providers import GenerationResult


class StructuredAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer_text: str = Field(min_length=1, max_length=12000)
    answer_status: Literal[
        "ANSWERED",
        "INSUFFICIENT_EVIDENCE",
        "CLARIFICATION_NEEDED",
        "CONFLICTING_EVIDENCE",
    ]
    source_ids: list[str] = Field(max_length=20)

    @field_validator("answer_text")
    @classmethod
    def reject_blank_answer(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Answer text cannot be blank")
        return normalized

    @field_validator("source_ids")
    @classmethod
    def require_unique_source_ids(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("Source identifiers must be unique")
        return values


class InvalidGenerationResponse(Exception):
    pass


INLINE_SOURCE_PATTERN = re.compile(r"\[(SOURCE_[1-9]\d*)\]")


def parse_and_validate_answer(
    result: GenerationResult,
    supplied_source_ids: set[str],
) -> StructuredAnswer:
    try:
        answer = StructuredAnswer.model_validate_json(result.text)
    except (ValidationError, ValueError, json.JSONDecodeError) as exc:
        raise InvalidGenerationResponse from exc

    inline_ids = set(INLINE_SOURCE_PATTERN.findall(answer.answer_text))
    declared_ids = set(answer.source_ids)
    if not declared_ids.issubset(supplied_source_ids):
        raise InvalidGenerationResponse("The response cited an unknown source")
    if inline_ids != declared_ids:
        raise InvalidGenerationResponse("Inline citations do not match source_ids")

    if answer.answer_status in {"ANSWERED", "CONFLICTING_EVIDENCE"}:
        if not declared_ids:
            raise InvalidGenerationResponse("Factual answers require citations")
    elif declared_ids:
        raise InvalidGenerationResponse(
            "Clarification and abstention responses must not cite sources"
        )
    return answer
