from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)


class GenerationError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 503,
        transient: bool = False,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.transient = transient
        super().__init__(message)


@dataclass(frozen=True)
class GenerationResult:
    text: str
    provider: str
    model: str
    finish_reason: str | None
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    latency_ms: int


class LLMProvider(Protocol):
    def generate(
        self,
        *,
        system_instruction: str,
        prompt: str,
        response_schema: dict[str, Any],
    ) -> GenerationResult: ...


@lru_cache(maxsize=8)
def _client(api_key: str, timeout_ms: int):
    from google import genai
    from google.genai import types

    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms),
    )


@lru_cache(maxsize=16)
def _provider_limiter(concurrency: int) -> threading.BoundedSemaphore:
    return threading.BoundedSemaphore(concurrency)


class GeminiProvider:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        if not settings.RAG_EXTERNAL_GENERATION_ENABLED:
            raise GenerationError(
                "GENERATION_DISABLED",
                "External answer generation is disabled by the operator.",
                status_code=503,
            )
        if settings.RAG_LLM_PROVIDER != "gemini":
            raise GenerationError(
                "GENERATION_PROVIDER_UNSUPPORTED",
                "The configured answer generation provider is unsupported.",
                status_code=503,
            )
        if not settings.RAG_LLM_MODEL or not settings.RAG_LLM_API_KEY:
            raise GenerationError(
                "GENERATION_NOT_CONFIGURED",
                "Answer generation is not configured by the operator.",
                status_code=503,
            )
        self._model = settings.RAG_LLM_MODEL.strip()
        self._api_key = settings.RAG_LLM_API_KEY.get_secret_value()

    def generate(
        self,
        *,
        system_instruction: str,
        prompt: str,
        response_schema: dict[str, Any],
    ) -> GenerationResult:
        from google.genai import errors, types

        timeout_ms = int(self._settings.RAG_LLM_REQUEST_TIMEOUT_SECONDS * 1000)
        try:
            client = _client(self._api_key, timeout_ms)
        except (ImportError, ValueError, OSError) as exc:
            logger.warning(
                "Gemini client initialization failed (exception_type=%s)",
                type(exc).__name__,
            )
            raise GenerationError(
                "GENERATION_PROVIDER_UNAVAILABLE",
                "The configured answer generation provider is unavailable.",
                status_code=503,
                transient=True,
            ) from exc

        attempts = self._settings.RAG_LLM_MAX_RETRIES + 1
        for attempt in range(attempts):
            started = time.perf_counter()
            try:
                with _provider_limiter(self._settings.RAG_LLM_CONCURRENCY):
                    response = client.models.generate_content(
                        model=self._model,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=system_instruction,
                            temperature=self._settings.RAG_LLM_TEMPERATURE,
                            max_output_tokens=self._settings.RAG_LLM_MAX_OUTPUT_TOKENS,
                            response_mime_type="application/json",
                            response_schema=response_schema,
                        ),
                    )
            except errors.APIError as exc:
                status_code = getattr(exc, "code", None)
                logger.warning(
                    "Gemini API request failed "
                    "(status_code=%s, exception_type=%s)",
                    status_code,
                    type(exc).__name__,
                )
                if status_code in (401, 403):
                    raise GenerationError(
                        "GENERATION_AUTHENTICATION_FAILED",
                        "The configured answer generation provider rejected its credentials.",
                        status_code=503,
                    ) from exc
                transient = status_code == 429 or (
                    isinstance(status_code, int) and status_code >= 500
                )
                if transient and attempt + 1 < attempts:
                    time.sleep(min(0.25 * (2**attempt), 2.0))
                    continue
                code = (
                    "GENERATION_RATE_LIMITED"
                    if status_code == 429
                    else "GENERATION_PROVIDER_UNAVAILABLE"
                )
                raise GenerationError(
                    code,
                    "The answer generation provider could not complete the request.",
                    status_code=503,
                    transient=transient,
                ) from exc
            except (httpx.TimeoutException, TimeoutError) as exc:
                if attempt + 1 < attempts:
                    time.sleep(min(0.25 * (2**attempt), 2.0))
                    continue
                logger.warning(
                    "Gemini API request timed out (exception_type=%s)",
                    type(exc).__name__,
                )
                raise GenerationError(
                    "GENERATION_TIMEOUT",
                    "The answer generation provider timed out.",
                    status_code=504,
                    transient=True,
                ) from exc
            except (httpx.HTTPError, OSError) as exc:
                if attempt + 1 < attempts:
                    time.sleep(min(0.25 * (2**attempt), 2.0))
                    continue
                logger.warning(
                    "Gemini API transport failed (exception_type=%s)",
                    type(exc).__name__,
                )
                raise GenerationError(
                    "GENERATION_PROVIDER_UNAVAILABLE",
                    "The answer generation provider is unavailable.",
                    status_code=503,
                    transient=True,
                ) from exc

            finish_reason = _finish_reason(response)
            if finish_reason in {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST"} or (
                _prompt_block_reason(response) in {"SAFETY", "PROHIBITED_CONTENT"}
            ):
                raise GenerationError(
                    "GENERATION_SAFETY_BLOCK",
                    "The answer was blocked by the provider's safety system.",
                    status_code=422,
                )
            try:
                text = getattr(response, "text", None)
            except (AttributeError, ValueError, TypeError) as exc:
                raise GenerationError(
                    "GENERATION_MALFORMED_RESPONSE",
                    "The answer generation provider returned a malformed response.",
                    status_code=502,
                ) from exc
            if not isinstance(text, str) or not text.strip():
                raise GenerationError(
                    "GENERATION_EMPTY_RESPONSE",
                    "The answer generation provider returned no structured response.",
                    status_code=502,
                )
            usage = getattr(response, "usage_metadata", None)
            return GenerationResult(
                text=text,
                provider="gemini",
                model=getattr(response, "model_version", None) or self._model,
                finish_reason=finish_reason,
                input_tokens=_usage_value(usage, "prompt_token_count"),
                output_tokens=_usage_value(usage, "candidates_token_count"),
                total_tokens=_usage_value(usage, "total_token_count"),
                latency_ms=max(0, int((time.perf_counter() - started) * 1000)),
            )

        raise GenerationError(
            "GENERATION_PROVIDER_UNAVAILABLE",
            "The answer generation provider is unavailable.",
            status_code=503,
            transient=True,
        )


def _usage_value(usage: Any, name: str) -> int | None:
    value = getattr(usage, name, None)
    return value if isinstance(value, int) and value >= 0 else None


def _finish_reason(response: Any) -> str | None:
    candidates = getattr(response, "candidates", None)
    if not candidates:
        return None
    reason = getattr(candidates[0], "finish_reason", None)
    if reason is None:
        return None
    name = getattr(reason, "name", None)
    return str(name or reason).split(".")[-1].upper()


def _prompt_block_reason(response: Any) -> str | None:
    feedback = getattr(response, "prompt_feedback", None)
    reason = getattr(feedback, "block_reason", None)
    if reason is None:
        return None
    name = getattr(reason, "name", None)
    return str(name or reason).split(".")[-1].upper()


def get_llm_provider(settings: Settings) -> LLMProvider:
    if settings.RAG_LLM_PROVIDER == "gemini":
        return GeminiProvider(settings)
    raise GenerationError(
        "GENERATION_PROVIDER_UNSUPPORTED",
        "The configured answer generation provider is unsupported.",
        status_code=503,
    )
