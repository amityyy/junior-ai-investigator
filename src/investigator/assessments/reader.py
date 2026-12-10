"""Read access to the prepared assessment snapshot. The API depends on this protocol only.
SnapshotAssessmentReader serves saved batches; UnavailableAssessmentReader reports none."""

from __future__ import annotations

from typing import Protocol

from investigator.contracts.assessment_detail import AssessmentDetail, CitationResolution
from investigator.contracts.cases import CaseDetail, QueueResponse
from investigator.contracts.common import KnownReasonCode, SourceStatus
from investigator.contracts.runtime import AssessmentBatchRead, LiveAIStatus


class AssessmentsNotReadyError(Exception):
    """No validated assessment batch is loaded, or it no longer matches the referral file."""


class CaseNotFoundError(LookupError):
    def __init__(self, case_id: str) -> None:
        super().__init__(case_id)
        self.case_id = case_id


class AssessmentNotFoundError(LookupError):
    """No such assessment on this case. Also raised for an assessment of another case."""


class CitationNotFoundError(LookupError):
    """The citation does not resolve on this case: unknown, malformed or from another case."""


class AssessmentReader(Protocol):
    """Everything the queue, case and citation routes need. Implementations never invent data."""

    def batch_status(self) -> AssessmentBatchRead: ...

    def get_queue(self, live_ai: LiveAIStatus) -> QueueResponse: ...

    def get_case(self, case_id: str, live_ai: LiveAIStatus) -> CaseDetail: ...

    def get_assessment(
        self, case_id: str, assessment_id: str, live_ai: LiveAIStatus
    ) -> AssessmentDetail: ...

    def resolve_citation(self, case_id: str, citation_id: str) -> CitationResolution: ...


class UnavailableAssessmentReader:
    """Reports that no batch is prepared. Never invents assessments."""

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

    def get_assessment(
        self, case_id: str, assessment_id: str, live_ai: LiveAIStatus
    ) -> AssessmentDetail:
        raise AssessmentsNotReadyError

    def resolve_citation(self, case_id: str, citation_id: str) -> CitationResolution:
        raise AssessmentsNotReadyError
