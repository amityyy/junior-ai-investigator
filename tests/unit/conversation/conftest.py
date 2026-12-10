"""A saved synthetic batch, document service and conversation service for chat tests."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from investigator.assessments.prompt import DraftRequest
from investigator.assessments.store import AssessmentStore
from investigator.contracts.assessment_detail import AssessmentDraft
from investigator.contracts.conversation import ReplyDraft, ReplyKind
from investigator.conversation import ChatStore, ConversationService
from investigator.conversation.tools import ReviewContext, ToolBox, no_review_context
from investigator.documents import (
    DocumentService,
    LocalDocumentStore,
    SqliteDocumentRepository,
    UploadedFile,
)
from investigator.knowledge.reader import KnowledgeReader
from investigator.referrals import CsvReferralReader, load_referral_csv
from investigator.rules import evaluate_batch
from investigator.storage.sqlite import migrate
from tests.builders import pdf_bytes
from tests.support import EDGE_CASES_CSV
from tests.unit.assessments.conftest import GENERATED_AT, make_triage
from tests.unit.assessments.fakes import FakeKnowledge, FakeModel, draft_for, model_error

Reply = Callable[[ToolBox], ReplyDraft]


def reply(*citation_ids: str, kind: ReplyKind = ReplyKind.ANSWER) -> ReplyDraft:
    return ReplyDraft(
        kind=kind,
        message="The duplicate flag drove the call.",
        citation_ids=list(citation_ids),
        suggested_step=None,
    )


class FakeChatModel:
    """Runs scripted turns in order (the last repeats); a turn may call tools first."""

    name = "fake-chat-model"

    def __init__(self, *turns: ReplyDraft | Exception | Reply) -> None:
        self._turns = list(turns)
        self.inputs: list[list[dict[str, Any]]] = []

    def reply(
        self, instructions: str, input_items: list[dict[str, Any]], tools: ToolBox
    ) -> ReplyDraft:
        self.inputs.append(input_items)
        turn = self._turns.pop(0) if len(self._turns) > 1 else self._turns[0]
        if isinstance(turn, Exception):
            raise turn
        return turn if isinstance(turn, ReplyDraft) else turn(tools)


def _batch_draft(request: DraftRequest) -> AssessmentDraft:
    if request.case_id == "C9002":
        return draft_for("C9002")
    raise model_error()


@dataclass
class World:
    db: Path
    assessments: AssessmentStore
    documents: DocumentService
    v1: str

    def service(
        self,
        chat: FakeChatModel | None = None,
        assessor: FakeModel | None = None,
        review_context: ReviewContext = no_review_context,
        *,
        knowledge: KnowledgeReader | None = None,
    ) -> ConversationService:
        return ConversationService(
            chats=ChatStore(self.db),
            assessments=self.assessments,
            referrals=CsvReferralReader(EDGE_CASES_CSV),
            documents=self.documents,
            knowledge=knowledge if knowledge is not None else FakeKnowledge(),
            corpus=None,
            chat_model=chat,
            assessment_model=assessor,
            review_context=review_context,
            clock=lambda: GENERATED_AT,
        )

    def upload_invoice(self, case_id: str = "C9002") -> str:
        data = pdf_bytes(["Corrected invoice: the second service line was voided."])
        result = self.documents.upload(
            case_id, UploadedFile(data=data, file_name="invoice.pdf", declared_media_type=None)
        )
        return result.document.document_id


@pytest.fixture
def world(tmp_path: Path) -> World:
    db = tmp_path / "state.sqlite3"
    migrate(db)
    referrals = load_referral_csv(EDGE_CASES_CSV)
    batch = make_triage(FakeModel(_batch_draft), FakeKnowledge()).run(evaluate_batch(referrals))
    assessments = AssessmentStore(db)
    assessments.save_batch(batch.info, batch.records, referral_fingerprint=referrals.fingerprint)
    documents = DocumentService(
        referrals=CsvReferralReader(EDGE_CASES_CSV),
        store=LocalDocumentStore(tmp_path / "documents"),
        repository=SqliteDocumentRepository(db),
    )
    v1 = next(
        r.summary.ref.assessment_id for r in batch.records if r.summary.ref.case_id == "C9002"
    )
    return World(db, assessments, documents, v1)
