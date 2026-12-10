"""Case conversation and reassessment. Both read the loaded batch; only these routes call a model
while the app runs, and neither can change a case's review status or decisions."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Path

from investigator.api.dependencies import ConversationServiceDep, SettingsDep
from investigator.api.errors import ApiError, error_responses
from investigator.assessments.model import FallbackReason
from investigator.assessments.reader import (
    AssessmentNotFoundError,
    AssessmentsNotReadyError,
    CaseNotFoundError,
)
from investigator.contracts.common import CASE_ID_PATTERN
from investigator.contracts.conversation import (
    AssessmentHistory,
    ChatRequest,
    ChatThread,
    ChatTurn,
    ReassessRequest,
    ReassessResult,
)
from investigator.contracts.errors import ErrorCode
from investigator.conversation import (
    ConversationFailedError,
    LiveAIUnavailableError,
    StaleAssessmentError,
)
from investigator.documents import DocumentNotFoundError

router = APIRouter(tags=["conversation"])

CaseIdPath = Annotated[str, Path(pattern=CASE_ID_PATTERN, description="Referral case ID")]

_LIVE_ERRORS = error_responses(
    ErrorCode.NOT_FOUND,
    ErrorCode.ASSESSMENTS_NOT_READY,
    ErrorCode.LIVE_AI_UNAVAILABLE,
    ErrorCode.UPSTREAM_TIMEOUT,
    ErrorCode.INVALID_MODEL_OUTPUT,
)


@contextmanager
def _errors(case_id: str) -> Iterator[None]:
    """One mapping for every conversation route, so failures always read the same way."""
    try:
        yield
    except AssessmentsNotReadyError:
        raise ApiError(ErrorCode.ASSESSMENTS_NOT_READY) from None
    except CaseNotFoundError:
        raise ApiError(ErrorCode.NOT_FOUND, f"Case {case_id} is not in this batch.") from None
    except AssessmentNotFoundError:
        # Also covers an assessment ID from another case: nothing about it is revealed.
        raise ApiError(ErrorCode.NOT_FOUND, f"That assessment is not on case {case_id}.") from None
    except DocumentNotFoundError as exc:
        message = f"Document {exc.document_id} is not on case {case_id}."
        raise ApiError(ErrorCode.NOT_FOUND, message) from None
    except LiveAIUnavailableError:
        raise ApiError(ErrorCode.LIVE_AI_UNAVAILABLE) from None
    except StaleAssessmentError as exc:
        raise ApiError(
            ErrorCode.STALE_ASSESSMENT,
            details={"current_assessment_id": exc.current_assessment_id},
        ) from None
    except ConversationFailedError as exc:
        code = (
            ErrorCode.UPSTREAM_TIMEOUT
            if exc.reason is FallbackReason.MODEL_TIMEOUT
            else ErrorCode.INVALID_MODEL_OUTPUT
        )
        raise ApiError(code, details={"reason": exc.reason.value}) from None


@router.get(
    "/cases/{case_id}/chat",
    response_model=ChatThread,
    responses=error_responses(ErrorCode.NOT_FOUND, ErrorCode.ASSESSMENTS_NOT_READY),
)
def get_chat(
    case_id: CaseIdPath, settings: SettingsDep, service: ConversationServiceDep
) -> ChatThread:
    """The case's one conversation thread, with version markers. Needs no model key."""
    with _errors(case_id):
        return service.thread(case_id, settings.live_ai_status())


@router.get(
    "/cases/{case_id}/assessment-versions",
    response_model=AssessmentHistory,
    responses=error_responses(ErrorCode.NOT_FOUND, ErrorCode.ASSESSMENTS_NOT_READY),
)
def get_assessment_versions(
    case_id: CaseIdPath, service: ConversationServiceDep
) -> AssessmentHistory:
    """Every saved version of the case's assessment, so changes between versions can be shown."""
    with _errors(case_id):
        return service.history(case_id)


@router.post("/cases/{case_id}/chat", response_model=ChatTurn, responses=_LIVE_ERRORS)
def send_chat(case_id: CaseIdPath, body: ChatRequest, service: ConversationServiceDep) -> ChatTurn:
    """Ask about the assessment on screen. A failed reply saves nothing and can be retried."""
    with _errors(case_id):
        return service.ask(case_id, body)


@router.post(
    "/cases/{case_id}/reassessments",
    status_code=201,
    response_model=ReassessResult,
    responses=error_responses(
        ErrorCode.NOT_FOUND,
        ErrorCode.STALE_ASSESSMENT,
        ErrorCode.ASSESSMENTS_NOT_READY,
        ErrorCode.LIVE_AI_UNAVAILABLE,
        ErrorCode.UPSTREAM_TIMEOUT,
        ErrorCode.INVALID_MODEL_OUTPUT,
    ),
)
def reassess(
    case_id: CaseIdPath, body: ReassessRequest, service: ConversationServiceDep
) -> ReassessResult:
    """Make a fresh AI call as a new version. Earlier versions and review status are kept."""
    with _errors(case_id):
        return service.reassess(case_id, body.expected_assessment_id)
