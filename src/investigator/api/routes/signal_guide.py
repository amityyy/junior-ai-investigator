"""The batch's AI-written signal guide and investigators' notes on it. Reading needs no model;
a note never changes a saved assessment, and the next guide reads it before it is written."""

from __future__ import annotations

from fastapi import APIRouter

from investigator.api.dependencies import SignalGuideServiceDep
from investigator.api.errors import ApiError, error_responses
from investigator.assessments.guide_service import (
    GuideNotFoundError,
    StaleGuideError,
    UnknownSignalError,
)
from investigator.contracts.errors import ErrorCode
from investigator.contracts.signal_guide import (
    SignalGuideNote,
    SignalGuideNoteRequest,
    SignalGuideRead,
)

router = APIRouter(tags=["signal guide"])


@router.get("/signal-guide", response_model=SignalGuideRead)
def get_signal_guide(service: SignalGuideServiceDep) -> SignalGuideRead:
    """How the AI read the ten signals for the loaded batch, with every investigator note."""
    return service.read()


@router.post(
    "/signal-guide/notes",
    status_code=201,
    response_model=SignalGuideNote,
    responses=error_responses(
        ErrorCode.NOT_FOUND, ErrorCode.STALE_ASSESSMENT, ErrorCode.INVALID_REQUEST
    ),
)
def add_signal_guide_note(
    body: SignalGuideNoteRequest, service: SignalGuideServiceDep
) -> SignalGuideNote:
    """Save the investigator's view on the guide on screen. Used when the next guide is written."""
    try:
        return service.add_note(body)
    except GuideNotFoundError:
        raise ApiError(ErrorCode.NOT_FOUND, "No signal guide is loaded.") from None
    except StaleGuideError as exc:
        raise ApiError(
            ErrorCode.STALE_ASSESSMENT,
            "A newer signal guide is loaded. Reload it before adding a note.",
            details={"expected_guide_id": exc.expected, "current_guide_id": exc.current},
        ) from None
    except UnknownSignalError:
        raise ApiError(
            ErrorCode.INVALID_REQUEST,
            "The note names a signal that is not one of the ten screening signals.",
        ) from None
