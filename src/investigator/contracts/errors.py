"""The one error shape every API failure uses, so the UI can explain what to do next."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field, StringConstraints

from investigator.contracts.common import ContractModel

REQUEST_ID_PATTERN = r"^[A-Za-z0-9._-]{8,64}$"

RequestId = Annotated[str, StringConstraints(pattern=REQUEST_ID_PATTERN)]


class ErrorCode(StrEnum):
    INVALID_REQUEST = "invalid_request"
    NOT_FOUND = "not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    UPLOAD_REJECTED = "upload_rejected"
    STALE_ASSESSMENT = "stale_assessment"
    REVIEW_BLOCKED = "review_blocked"
    ASSESSMENTS_NOT_READY = "assessments_not_ready"
    REFERRALS_UNAVAILABLE = "referrals_unavailable"
    LIVE_AI_UNAVAILABLE = "live_ai_unavailable"
    UPSTREAM_TIMEOUT = "upstream_timeout"
    INVALID_MODEL_OUTPUT = "invalid_model_output"
    INTERNAL_ERROR = "internal_error"


class FieldIssue(ContractModel):
    """Which input was wrong. Never echoes the submitted value, which may be chat text."""

    location: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    message: Annotated[str, StringConstraints(min_length=1, max_length=300)]


class ErrorBody(ContractModel):
    code: ErrorCode
    message: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    request_id: RequestId
    retryable: bool
    field_issues: list[FieldIssue] = Field(default_factory=list, max_length=50)
    details: dict[str, str] = Field(default_factory=dict, max_length=20)


class ErrorEnvelope(ContractModel):
    error: ErrorBody
