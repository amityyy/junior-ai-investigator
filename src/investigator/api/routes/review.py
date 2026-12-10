"""Human review: finding verdicts, notes, the case decision, Quick review moves and the records
request. Every write names the assessment on screen; the backend applies the safety limits."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Path

from investigator.api.dependencies import ReviewServiceDep
from investigator.api.errors import ApiError, error_responses
from investigator.assessments.reader import AssessmentsNotReadyError, CaseNotFoundError
from investigator.contracts.common import CASE_ID_PATTERN
from investigator.contracts.errors import ErrorCode
from investigator.contracts.review import (
    FINDING_ID_PATTERN,
    CaseNote,
    CaseReview,
    DispositionRecord,
    DispositionRequest,
    FindingDecision,
    FindingDecisionRequest,
    LaneOverride,
    LaneOverrideRequest,
    NoteCreate,
    RecordsRequestDraft,
    RecordsRequestSave,
)
from investigator.review import FindingNotFoundError, ReviewBlockedError, StaleAssessmentError

router = APIRouter(tags=["review"])

CaseIdPath = Annotated[str, Path(pattern=CASE_ID_PATTERN, description="Referral case ID")]
FindingIdPath = Annotated[
    str, Path(pattern=FINDING_ID_PATTERN, description="Finding ID on the assessment, e.g. f1")
]

_READ_ERRORS = error_responses(ErrorCode.NOT_FOUND, ErrorCode.ASSESSMENTS_NOT_READY)
_WRITE_ERRORS = error_responses(
    ErrorCode.NOT_FOUND,
    ErrorCode.ASSESSMENTS_NOT_READY,
    ErrorCode.STALE_ASSESSMENT,
    ErrorCode.REVIEW_BLOCKED,
)


@contextmanager
def _review_errors(case_id: str) -> Iterator[None]:
    """Translate review failures into the documented API errors. Nothing is saved on error."""
    try:
        yield
    except AssessmentsNotReadyError:
        raise ApiError(ErrorCode.ASSESSMENTS_NOT_READY) from None
    except CaseNotFoundError:
        raise ApiError(ErrorCode.NOT_FOUND, f"Case {case_id} is not in this batch.") from None
    except FindingNotFoundError as exc:
        message = f"The assessment on screen has no finding {exc.args[0]}."
        raise ApiError(ErrorCode.NOT_FOUND, message) from None
    except StaleAssessmentError as exc:
        raise ApiError(
            ErrorCode.STALE_ASSESSMENT,
            details={
                "expected_assessment_id": exc.expected,
                "current_assessment_id": exc.current,
            },
        ) from None
    except ReviewBlockedError as exc:
        details = {"reason": exc.reason.value}
        # Error details are flat strings, so hold codes are joined with commas.
        if exc.holds:
            details["holds"] = ",".join(hold.code.value for hold in exc.holds)
        raise ApiError(ErrorCode.REVIEW_BLOCKED, exc.message, details=details) from None


@router.get("/cases/{case_id}/review", response_model=CaseReview, responses=_READ_ERRORS)
def get_review(case_id: CaseIdPath, service: ReviewServiceDep) -> CaseReview:
    """Saved decisions, notes, any lane move, and whether closing is allowed."""
    with _review_errors(case_id):
        return service.review(case_id)


@router.post(
    "/cases/{case_id}/notes", status_code=201, response_model=CaseNote, responses=_READ_ERRORS
)
def add_note(case_id: CaseIdPath, note: NoteCreate, service: ReviewServiceDep) -> CaseNote:
    """Save a timestamped note without deciding the case. Notes are the investigator's report."""
    with _review_errors(case_id):
        return service.add_note(case_id, note)


@router.post(
    "/cases/{case_id}/findings/{finding_id}/decision",
    status_code=201,
    response_model=FindingDecision,
    responses=_WRITE_ERRORS,
)
def decide_finding(
    case_id: CaseIdPath,
    finding_id: FindingIdPath,
    request: FindingDecisionRequest,
    service: ReviewServiceDep,
) -> FindingDecision:
    """Accept or reject one finding; rejecting needs a reason. The latest verdict counts."""
    with _review_errors(case_id):
        return service.decide_finding(case_id, finding_id, request)


@router.post(
    "/cases/{case_id}/disposition",
    status_code=201,
    response_model=DispositionRecord,
    responses=_WRITE_ERRORS,
)
def decide_case(
    case_id: CaseIdPath, request: DispositionRequest, service: ReviewServiceDep
) -> DispositionRecord:
    """Record the investigator's decision. Closing is refused while a safety hold applies."""
    with _review_errors(case_id):
        return service.decide(case_id, request)


@router.post(
    "/cases/{case_id}/lane-override",
    status_code=201,
    response_model=LaneOverride,
    responses=_WRITE_ERRORS,
)
def move_to_verify_next(
    case_id: CaseIdPath, request: LaneOverrideRequest, service: ReviewServiceDep
) -> LaneOverride:
    """Move a Quick review case to Verify next, with a reason. It cannot be moved back."""
    with _review_errors(case_id):
        return service.move_to_verify_next(case_id, request)


@router.get(
    "/cases/{case_id}/records-request", response_model=RecordsRequestDraft, responses=_READ_ERRORS
)
def get_records_request(case_id: CaseIdPath, service: ReviewServiceDep) -> RecordsRequestDraft:
    """The latest saved records request, or a template filled from the case."""
    with _review_errors(case_id):
        return service.records_request(case_id)


@router.post(
    "/cases/{case_id}/records-request",
    status_code=201,
    response_model=RecordsRequestDraft,
    responses=_WRITE_ERRORS,
)
def save_records_request(
    case_id: CaseIdPath, request: RecordsRequestSave, service: ReviewServiceDep
) -> RecordsRequestDraft:
    """Save an edited records request as a new version. Nothing is sent from the app."""
    with _review_errors(case_id):
        return service.save_records_request(case_id, request)
