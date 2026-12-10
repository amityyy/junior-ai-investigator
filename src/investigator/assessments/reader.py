"""Read access to the prepared assessment snapshot. The API depends on this protocol only;
PR #5 adds the real reader, and until then UnavailableAssessmentReader reports no batch."""

from __future__ import annotations

from typing import Protocol

from investigator.contracts.cases import CaseDetail, QueueResponse
from investigator.contracts.common import KnownReasonCode, SourceStatus
from investigator.contracts.runtime import AssessmentBatchRead, LiveAIStatus


class AssessmentsNotReadyError(Exception):
    """No validated assessment batch is loaded."""


class CaseNotFoundError(LookupError):
    def __init__(self, case_id: str) -> None:
        super().__init__(case_id)
        self.case_id = case_id


class AssessmentReader(Protocol):
    """Everything the queue and case routes need. Implementations must never invent data."""

    def batch_status(self) -> AssessmentBatchRead: ...

    def get_queue(self, live_ai: LiveAIStatus) -> QueueResponse: ...

    def get_case(self, case_id: str, live_ai: LiveAIStatus) -> CaseDetail: ...


class UnavailableAssessmentReader:
    """Default reader until a batch is prepared. Never invents assessments."""

    SOURCE_ID = "assessment_batch"

    def batch_status(self) -> AssessmentBatchRead:
        return AssessmentBatchRead(
            status=SourceStatus.UNAVAILABLE,
            source_id=self.SOURCE_ID,
            reason_code=KnownReasonCode.NOT_GENERATED,
        )

    def get_queue(self, live_ai: LiveAIStatus) -> QueueResponse:
        raise AssessmentsNotReadyError

    def get_case(self, case_id: str, live_ai: LiveAIStatus) -> CaseDetail:
        raise AssessmentsNotReadyError
