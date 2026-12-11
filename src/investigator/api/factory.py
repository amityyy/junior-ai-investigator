"""Application factory. Wires settings, middleware, error handling, routes and the static UI."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.routing import APIRoute

from investigator import __version__
from investigator.api.errors import install_error_handlers
from investigator.api.frontend import mount_frontend
from investigator.api.request_context import RequestContextMiddleware
from investigator.api.routes import discover_routers
from investigator.assessments.guide_service import SignalGuideService
from investigator.assessments.model import OpenAIAssessmentModel
from investigator.assessments.reader import AssessmentReader
from investigator.assessments.snapshot import SnapshotAssessmentReader
from investigator.assessments.store import AssessmentStore
from investigator.config import Settings
from investigator.conversation import (
    ChatStore,
    ConversationService,
    OpenAIChatModel,
    review_context_from,
)
from investigator.documents import (
    DocumentService,
    DocumentSettings,
    DocumentStore,
    LocalDocumentStore,
    SqliteDocumentRepository,
    ensure_private,
)
from investigator.knowledge.connect import connect_knowledge
from investigator.logging_config import configure_logging
from investigator.referrals import CsvReferralReader, ReferralReader, ReferralSettings
from investigator.review import ReviewService, ReviewStatusOverlay, SqliteReviewRepository
from investigator.storage.sqlite import migrate

API_PREFIX = "/api"

logger = logging.getLogger("investigator.app")


def _operation_id(route: APIRoute) -> str:
    """Readable, stable operation IDs (the handler name) for OpenAPI and generated TS types."""
    return route.name


def _conversation_service(
    settings: Settings,
    referrals: ReferralReader,
    documents: DocumentService,
    review: ReviewService,
    chats: ChatStore,
) -> ConversationService:
    """Live models only when configured; the thread stays readable without them."""
    api_key, model = settings.openai_api_key(), settings.openai_model
    chat_model: OpenAIChatModel | None = None
    assessment_model: OpenAIAssessmentModel | None = None
    if api_key is not None and model is not None:
        chat_model = OpenAIChatModel(api_key=api_key, model=model)
        assessment_model = OpenAIAssessmentModel(api_key=api_key, model=model)
    knowledge = connect_knowledge(api_key)
    return ConversationService(
        chats=chats,
        assessments=AssessmentStore(settings.sqlite_path),
        referrals=referrals,
        documents=documents,
        knowledge=knowledge.reader,
        corpus=knowledge.corpus,
        chat_model=chat_model,
        assessment_model=assessment_model,
        review_context=review_context_from(review.review),
    )


def create_app(
    settings: Settings | None = None,
    *,
    assessment_reader: AssessmentReader | None = None,
    referral_reader: ReferralReader | None = None,
    document_store: DocumentStore | None = None,
    conversation_service: ConversationService | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    configure_logging(settings.log_level, settings.log_file)
    # Reads the file on each request, so a missing CSV is a 503 later, not a startup failure.
    referral_reader = referral_reader or CsvReferralReader(ReferralSettings.from_env().csv_path)
    if document_store is None:
        store_dir = DocumentSettings.from_env().store_dir
        # Originals are only ever served after a case check, never as static files.
        ensure_private(store_dir, [settings.frontend_dist])
        document_store = LocalDocumentStore(store_dir)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # Apply pending SQLite migrations before the first request is served.
        applied = migrate(settings.sqlite_path)
        if applied:
            logger.info("applied %d SQLite migration(s)", len(applied))
        yield

    app = FastAPI(
        title="Junior AI Investigator API",
        version=__version__,
        summary="Prepared referral assessments, evidence and human review for investigators.",
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
        lifespan=lifespan,
        generate_unique_id_function=_operation_id,
    )
    app.state.settings = settings
    app.state.referral_reader = referral_reader
    # Documents share the referral reader, so uploads check the same case list the queue uses.
    document_service = DocumentService(
        referrals=referral_reader,
        store=document_store,
        repository=SqliteDocumentRepository(settings.sqlite_path),
    )
    app.state.document_service = document_service
    app.state.signal_guide_service = SignalGuideService(AssessmentStore(settings.sqlite_path))
    chats = ChatStore(settings.sqlite_path)
    # The saved batch in SQLite; with none loaded, routes report assessments_not_ready.
    batch_reader = assessment_reader or SnapshotAssessmentReader(
        AssessmentStore(settings.sqlite_path),
        referral_reader,
        documents=document_service,
        chat_passage=chats.cited_passage,
    )
    review_repository = SqliteReviewRepository(settings.sqlite_path)
    # Queue and case reads show the investigator's saved status; review checks the raw batch.
    app.state.assessment_reader = ReviewStatusOverlay(batch_reader, review_repository)
    app.state.review_service = ReviewService(
        lambda case_id: batch_reader.get_case(case_id, settings.live_ai_status()),
        lambda case_id, assessment_id: (
            batch_reader.get_assessment(
                case_id, assessment_id, settings.live_ai_status()
            ).assessment
        ),
        review_repository,
    )
    # Chat reads the saved review (read-only) and reassessment weighs it; neither writes it.
    app.state.conversation_service = conversation_service or _conversation_service(
        settings, referral_reader, document_service, app.state.review_service, chats
    )

    install_error_handlers(app)
    app.add_middleware(RequestContextMiddleware)
    for router in discover_routers():
        app.include_router(router, prefix=API_PREFIX)
    # Last, so its catch-all route never shadows an API route.
    mount_frontend(app, settings.frontend_dist)
    return app
