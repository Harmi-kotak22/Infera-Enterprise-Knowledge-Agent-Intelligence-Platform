from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.modules.conversations.prompt import (
    SYSTEM_INSTRUCTION,
    build_generation_prompt,
)
from app.modules.rag.retrieval.schemas import RetrievedChunk


@dataclass(frozen=True)
class ContextEvidence:
    source_id: str
    chunk: RetrievedChunk

    def as_prompt_object(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "document_title": self.chunk.document_title,
            "document_version_id": str(self.chunk.document_version_id),
            "version_number": self.chunk.version_number,
            "page_numbers": self.chunk.source_page_numbers,
            "content": self.chunk.content,
        }


@dataclass(frozen=True)
class GenerationContext:
    evidence: list[ContextEvidence]
    history: list[dict[str, str]]
    prompt: str
    token_estimate: int
    token_count_is_estimate: bool = True


def _token_upper_estimate(value: str) -> int:
    return len(value.encode("utf-8"))


def build_generation_context(
    settings: Settings,
    *,
    original_question: str,
    retrieval_query: str,
    history: list[dict[str, str]],
    retrieved: list[RetrievedChunk],
) -> GenerationContext:
    included: list[ContextEvidence] = []
    seen_content: list[str] = []
    for chunk in retrieved:
        if any(
            chunk.content == prior
            or (
                min(len(chunk.content), len(prior)) >= 80
                and min(len(chunk.content), len(prior))
                / max(len(chunk.content), len(prior))
                >= 0.5
                and (chunk.content in prior or prior in chunk.content)
            )
            for prior in seen_content
        ):
            continue
        source_id = f"SOURCE_{len(included) + 1}"
        candidate = ContextEvidence(source_id=source_id, chunk=chunk)
        candidate_evidence = [item.as_prompt_object() for item in included]
        candidate_evidence.append(candidate.as_prompt_object())
        prompt = build_generation_prompt(
            original_question=original_question,
            retrieval_query=retrieval_query,
            history=history,
            evidence=candidate_evidence,
        )
        total_estimate = (
            _token_upper_estimate(SYSTEM_INSTRUCTION)
            + _token_upper_estimate(prompt)
            + settings.RAG_LLM_MAX_OUTPUT_TOKENS
        )
        if total_estimate > settings.RAG_CONTEXT_TOKEN_BUDGET:
            continue
        included.append(candidate)
        seen_content.append(chunk.content)

    prompt = build_generation_prompt(
        original_question=original_question,
        retrieval_query=retrieval_query,
        history=history,
        evidence=[item.as_prompt_object() for item in included],
    )
    estimate = (
        _token_upper_estimate(SYSTEM_INSTRUCTION)
        + _token_upper_estimate(prompt)
        + settings.RAG_LLM_MAX_OUTPUT_TOKENS
    )
    return GenerationContext(
        evidence=included,
        history=history,
        prompt=prompt,
        token_estimate=estimate,
    )
