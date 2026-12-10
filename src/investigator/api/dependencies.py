"""FastAPI dependencies. Routes ask for collaborators here instead of importing globals."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import Depends, Request

from investigator.assessments.reader import AssessmentReader
from investigator.config import Settings


def get_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_assessment_reader(request: Request) -> AssessmentReader:
    return cast(AssessmentReader, request.app.state.assessment_reader)


SettingsDep = Annotated[Settings, Depends(get_settings)]
AssessmentReaderDep = Annotated[AssessmentReader, Depends(get_assessment_reader)]
