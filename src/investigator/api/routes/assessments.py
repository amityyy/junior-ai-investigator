"""Saved assessments and citation resolution. Both read the loaded batch; neither calls a model."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path

from investigator.api.dependencies import AssessmentReaderDep, SettingsDep
from investigator.api.errors import ApiError, error_responses
from investigator.assessments.reader import (
    AssessmentNotFoundError,
    AssessmentsNotReadyError,
    CaseNotFoundError,
    CitationNotFoundError,
)
from investigator.contracts.assessment_detail import AssessmentDetail, CitationResolution
from investigator.contracts.assessments import ASSESSMENT_ID_PATTERN
from investigator.contracts.common import CASE_ID_PATTERN
from investigator.contracts.errors import ErrorCode

router = APIRouter(tags=["assessments"])

CaseIdPath = Annotated[str, Path(pattern=CASE_ID_PATTERN, description="Referral case ID")]
AssessmentIdPath = Annotated[
    str, Path(pattern=ASSESSMENT_ID_PATTERN, description="Assessment ID shown with the call")
]
CitationIdPath = Annotated[
    str, Path(min_length=3, max_length=200, description="E, D or K citation ID, e.g. E:C1050:state")
]

_ERRORS = error_responses(ErrorCode.NOT_FOUND, ErrorCode.ASSESSMENTS_NOT_READY)


@router.get(
    "/cases/{case_id}/assessments/{assessment_id}",
    response_model=AssessmentDetail,
    responses=_ERRORS,
)
def get_assessment(
    case_id: CaseIdPath,
    assessment_id: AssessmentIdPath,
    settings: SettingsDep,
    reader: AssessmentReaderDep,
) -> AssessmentDetail:
    """One saved assessment version, exactly as validated, with its evidence and guidance."""
    try:
        return reader.get_assessment(case_id, assessment_id, settings.live_ai_status())
    except AssessmentsNotReadyError:
        raise ApiError(ErrorCode.ASSESSMENTS_NOT_READY) from None
    except CaseNotFoundError:
        raise ApiError(ErrorCode.NOT_FOUND, f"Case {case_id} is not in this batch.") from None
    except AssessmentNotFoundError:
        message = f"Assessment {assessment_id} is not on case {case_id}."
        raise ApiError(ErrorCode.NOT_FOUND, message) from None


@router.get(
    "/cases/{case_id}/citations/{citation_id}",
    response_model=CitationResolution,
    responses=_ERRORS,
)
def resolve_citation(
    case_id: CaseIdPath, citation_id: CitationIdPath, reader: AssessmentReaderDep
) -> CitationResolution:
    """Open a citation: the supplied field, the uploaded page or the public passage it points to."""
    try:
        return reader.resolve_citation(case_id, citation_id)
    except AssessmentsNotReadyError:
        raise ApiError(ErrorCode.ASSESSMENTS_NOT_READY) from None
    except (CaseNotFoundError, CitationNotFoundError):
        # One answer for unknown, malformed and other-case citations, so nothing leaks.
        message = f"Citation {citation_id} does not resolve on case {case_id}."
        raise ApiError(ErrorCode.NOT_FOUND, message) from None
