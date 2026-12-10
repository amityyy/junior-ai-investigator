"""Liveness and runtime mode: is the backend up, is live AI on, which assessments are loaded."""

from __future__ import annotations

from fastapi import APIRouter

from investigator import __version__
from investigator.api.dependencies import AssessmentReaderDep, SettingsDep
from investigator.api.errors import error_responses
from investigator.contracts.runtime import HealthResponse, RuntimeInfo

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse, responses=error_responses())
def get_health() -> HealthResponse:
    """Liveness check used by the browser and launch scripts. Makes no model call."""
    return HealthResponse()


@router.get("/runtime", response_model=RuntimeInfo, responses=error_responses())
def get_runtime(settings: SettingsDep, reader: AssessmentReaderDep) -> RuntimeInfo:
    """Tell the UI whether it is showing replayed, generated or fixture assessments and whether
    live AI (chat and reassessment) is available. Never includes secrets."""
    return RuntimeInfo(
        app_version=__version__,
        live_ai=settings.live_ai_status(),
        assessments=reader.batch_status(),
    )
