"""FastAPI dependencies. Routes ask for collaborators here instead of importing globals."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import Depends, Request

from investigator.assessments.guide_service import SignalGuideService
from investigator.assessments.reader import AssessmentReader
from investigator.config import Settings
from investigator.conversation import ConversationService
from investigator.documents import DocumentService
from investigator.referrals import ReferralReader
from investigator.review import ReviewService


def get_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_assessment_reader(request: Request) -> AssessmentReader:
    return cast(AssessmentReader, request.app.state.assessment_reader)


def get_referral_reader(request: Request) -> ReferralReader:
    return cast(ReferralReader, request.app.state.referral_reader)


def get_document_service(request: Request) -> DocumentService:
    return cast(DocumentService, request.app.state.document_service)


def get_conversation_service(request: Request) -> ConversationService:
    return cast(ConversationService, request.app.state.conversation_service)


def get_review_service(request: Request) -> ReviewService:
    return cast(ReviewService, request.app.state.review_service)


def get_signal_guide_service(request: Request) -> SignalGuideService:
    return cast(SignalGuideService, request.app.state.signal_guide_service)


SettingsDep = Annotated[Settings, Depends(get_settings)]
AssessmentReaderDep = Annotated[AssessmentReader, Depends(get_assessment_reader)]
ReferralReaderDep = Annotated[ReferralReader, Depends(get_referral_reader)]
DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]
ConversationServiceDep = Annotated[ConversationService, Depends(get_conversation_service)]
ReviewServiceDep = Annotated[ReviewService, Depends(get_review_service)]
SignalGuideServiceDep = Annotated[SignalGuideService, Depends(get_signal_guide_service)]
