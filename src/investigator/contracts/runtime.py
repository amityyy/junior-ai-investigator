"""Runtime status: whether the backend is up, live AI is configured and assessments are loaded."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import StringConstraints, model_validator

from investigator.contracts.assessments import AssessmentBatchInfo
from investigator.contracts.common import ContractModel, ReadResult, ReasonCode


class HealthResponse(ContractModel):
    status: Literal["ok"] = "ok"


class LiveAIStatus(ContractModel):
    """Whether chat and reassessment can call the model. Saved assessments work either way."""

    enabled: bool
    model: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None = None
    reason_code: ReasonCode | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.enabled and (self.model is None or self.reason_code is not None):
            raise ValueError("enabled live AI must name a model and have no reason_code")
        if not self.enabled and self.reason_code is None:
            raise ValueError("disabled live AI must explain why with a reason_code")
        return self


class AssessmentBatchRead(ReadResult[AssessmentBatchInfo]):
    """The loaded assessment batch, or why none is loaded."""


class RuntimeInfo(ContractModel):
    app_version: Annotated[str, StringConstraints(min_length=1, max_length=40)]
    live_ai: LiveAIStatus
    assessments: AssessmentBatchRead
