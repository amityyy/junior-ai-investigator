"""Queue and case reads. Served from the prepared assessment snapshot; no model call."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path

from investigator.api.dependencies import AssessmentReaderDep, SettingsDep
from investigator.api.errors import ApiError, error_responses
from investigator.assessments.reader import AssessmentsNotReadyError, CaseNotFoundError
from investigator.contracts.cases import CaseDetail, QueueResponse
from investigator.contracts.common import CASE_ID_PATTERN
from investigator.contracts.errors import ErrorCode

router = APIRouter(tags=["cases"])

CaseIdPath = Annotated[str, Path(pattern=CASE_ID_PATTERN, description="Referral case ID")]


@router.get(
    "/queue",
    response_model=QueueResponse,
    responses=error_responses(ErrorCode.ASSESSMENTS_NOT_READY),
)
def get_queue(settings: SettingsDep, reader: AssessmentReaderDep) -> QueueResponse:
    """The prepared queue, grouped into review lanes."""
    try:
        return reader.get_queue(settings.live_ai_status())
    except AssessmentsNotReadyError:
        raise ApiError(ErrorCode.ASSESSMENTS_NOT_READY) from None


@router.get(
    "/cases/{case_id}",
    response_model=CaseDetail,
    responses=error_responses(ErrorCode.NOT_FOUND, ErrorCode.ASSESSMENTS_NOT_READY),
)
def get_case(case_id: CaseIdPath, settings: SettingsDep, reader: AssessmentReaderDep) -> CaseDetail:
    """One case with its current assessment, supplied evidence and source availability."""
    try:
        return reader.get_case(case_id, settings.live_ai_status())
    except AssessmentsNotReadyError:
        raise ApiError(ErrorCode.ASSESSMENTS_NOT_READY) from None
    except CaseNotFoundError:
        raise ApiError(ErrorCode.NOT_FOUND, f"Case {case_id} is not in this batch.") from None
