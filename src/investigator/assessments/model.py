"""The model behind a protocol. The OpenAI adapter asks for the AssessmentDraft schema through
structured outputs; every failure becomes a ModelCallError with a stable reason code."""

from __future__ import annotations

import logging
from enum import StrEnum
from typing import Final, Protocol

import openai
from openai.types.responses import EasyInputMessageParam, ResponseInputMessageContentListParam
from pydantic import ValidationError

from investigator.assessments.prompt import DraftRequest, feedback_text
from investigator.assessments.schema import constrained_schema
from investigator.contracts.assessment_detail import AssessmentDraft

DEFAULT_TIMEOUT_SECONDS = 90.0
# GPT-5.4 models default to no reasoning. Triage runs offline, so it spends effort on judgment.
# This is part of the request: bump PROMPT_VERSION when it changes.
REASONING_EFFORT: Final = "medium"

logger = logging.getLogger("investigator.assessments")


class FallbackReason(StrEnum):
    """Why a case got the rules-only fallback instead of an AI draft."""

    MODEL_TIMEOUT = "model_timeout"
    MODEL_ERROR = "model_error"
    MODEL_REFUSED = "model_refused"
    INVALID_MODEL_OUTPUT = "invalid_model_output"


class ModelCallError(RuntimeError):
    def __init__(self, reason: FallbackReason, *, retryable: bool) -> None:
        super().__init__(reason.value)
        self.reason = reason
        self.retryable = retryable


class AssessmentModel(Protocol):
    @property
    def name(self) -> str: ...

    def draft(self, request: DraftRequest) -> AssessmentDraft:
        """One structured draft, or raise ModelCallError."""
        ...


class OpenAIAssessmentModel:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        client: openai.OpenAI | None = None,
    ) -> None:
        self._model = model
        # Triage retries once itself, so the SDK must not retry on top of that.
        self._client = client or openai.OpenAI(
            api_key=api_key, timeout=timeout_seconds, max_retries=0
        )

    @property
    def name(self) -> str:
        return self._model

    def draft(self, request: DraftRequest) -> AssessmentDraft:
        schema = constrained_schema(request.evidence_ids, request.passage_ids, request.signals)
        content: ResponseInputMessageContentListParam = [
            {"type": "input_text", "text": f"CASE EVIDENCE\n{request.case_evidence}"},
            {"type": "input_text", "text": f"PUBLIC GUIDANCE\n{request.public_guidance}"},
        ]
        if request.feedback:
            content.append({"type": "input_text", "text": feedback_text(request.feedback)})
        message: EasyInputMessageParam = {"role": "user", "content": content}
        try:
            response = self._client.responses.create(
                model=self._model,
                instructions=request.instructions,
                input=[message],
                text={
                    "format": {
                        "type": "json_schema",
                        "name": "assessment_draft",
                        "schema": schema,
                        "strict": True,
                    }
                },
                reasoning={"effort": REASONING_EFFORT},
                # Do not keep case evidence on the provider side beyond the request.
                store=False,
            )
        except openai.APITimeoutError:
            raise ModelCallError(FallbackReason.MODEL_TIMEOUT, retryable=True) from None
        except (openai.RateLimitError, openai.APIConnectionError, openai.InternalServerError):
            raise ModelCallError(FallbackReason.MODEL_ERROR, retryable=True) from None
        except openai.OpenAIError as exc:
            # Log the type only; the message can echo the request, which holds case evidence.
            logger.warning("model call failed for %s: %s", request.case_id, type(exc).__name__)
            raise ModelCallError(FallbackReason.MODEL_ERROR, retryable=False) from None
        if response.status == "incomplete":
            # Cut off by the output limit (retry) or a content filter (do not).
            reason = response.incomplete_details.reason if response.incomplete_details else None
            if reason == "content_filter":
                raise ModelCallError(FallbackReason.MODEL_REFUSED, retryable=False)
            raise ModelCallError(FallbackReason.INVALID_MODEL_OUTPUT, retryable=True)
        if not response.output_text:
            raise ModelCallError(FallbackReason.MODEL_REFUSED, retryable=False)
        try:
            return AssessmentDraft.model_validate_json(response.output_text)
        except ValidationError:
            raise ModelCallError(FallbackReason.INVALID_MODEL_OUTPUT, retryable=True) from None
