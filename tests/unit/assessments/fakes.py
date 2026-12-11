"""Test doubles for triage. Scripted drafts here are test data, never a replay or model output."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

from investigator.assessments.model import FallbackReason, ModelCallError
from investigator.assessments.prompt import DraftRequest
from investigator.contracts.assessment_detail import (
    ActionType,
    AssessmentDraft,
    DraftAction,
    DraftArgument,
    DraftFinding,
    DraftHypothesis,
    DraftSignalWeighting,
    DraftStep,
    HypothesisKind,
    SignalWeight,
)
from investigator.contracts.assessments import Confidence, RiskLevel, TriageCall
from investigator.contracts.common import SourceStatus
from investigator.contracts.knowledge import (
    KnowledgeCardsRead,
    KnowledgePassage,
    KnowledgePassageHit,
    KnowledgePassageRead,
    KnowledgeSearchRead,
    KnowledgeSearchRequest,
    KnowledgeSearchResult,
    KnowledgeSource,
    KnowledgeTopic,
    RetrievalMode,
)

PASSAGE = KnowledgePassage(
    passage_id="test-compare-lines",
    citation_id="K:test-compare-lines",
    source=KnowledgeSource(
        source_id="test_source",
        publisher="Test publisher",
        title="Synthetic guidance",
        url="https://example.org/guidance",
        scope="Synthetic test passage, not real guidance.",
        retrieved_on=date(2026, 1, 1),
        content_sha256="0" * 64,
    ),
    locator="Section 1",
    text="Compare the service lines and payment records before treating a duplicate as paid.",
    topics=[KnowledgeTopic.DUPLICATE_BILLING],
)


def draft_for(case_id: str, **changes: Any) -> AssessmentDraft:
    """A draft that passes every check for edge-case C9002 (High, duplicate flag, 10 visits)."""

    def e(field: str) -> str:
        return f"E:{case_id}:{field}"

    draft = AssessmentDraft(
        triage_call=TriageCall.NEEDS_VERIFICATION,
        risk_level=RiskLevel.HIGH,
        confidence=Confidence.MEDIUM,
        confidence_reason="The signals point the same way, but no service records are connected.",
        signal_weighting=[
            DraftSignalWeighting(
                signal="duplicate_service_billed",
                weight=SignalWeight.DRIVES_CALL,
                reason="A reported duplicate service needs the billed lines checked.",
                evidence_ids=[e("duplicate_service_billed")],
            ),
            DraftSignalWeighting(
                signal="weekly_visit_frequency",
                weight=SignalWeight.SUPPORTS,
                reason="Heavy weekly visits for in-home care.",
                evidence_ids=[e("weekly_visit_frequency")],
            ),
        ],
        hypotheses=[
            DraftHypothesis(
                kind=HypothesisKind.LEGITIMATE,
                explanation="A corrected resubmission replaced the original line.",
                evidence_for=[],
                evidence_against=[e("weekly_visit_frequency")],
                guidance_ids=[],
                deciding_record="Original and corrected service lines",
            ),
            DraftHypothesis(
                kind=HypothesisKind.CONCERNING,
                explanation="The same service may have been billed twice.",
                evidence_for=[e("duplicate_service_billed")],
                evidence_against=[],
                guidance_ids=[PASSAGE.citation_id],
                deciding_record="Payment history for both lines",
            ),
        ],
        case_for=DraftArgument(
            text="A duplicate flag alongside heavy visits.",
            evidence_ids=[e("duplicate_service_billed"), e("weekly_visit_frequency")],
        ),
        case_against=DraftArgument(
            text="A corrected resubmission could explain the duplicate flag.",
            evidence_ids=[e("duplicate_service_billed")],
        ),
        takeaway="Needs verification of the billed lines before any conclusion.",
        findings=[
            DraftFinding(
                text="The duplicate flag with 10 weekly visits warrants reconciling the lines.",
                evidence_ids=[e("duplicate_service_billed"), e("weekly_visit_frequency")],
            )
        ],
        recommended_action=DraftAction(
            action_type=ActionType.REQUEST_RECORDS,
            steps=[
                DraftStep(
                    text="Compare the original and corrected service lines with payment history.",
                    evidence_ids=[e("duplicate_service_billed")],
                    guidance_ids=[PASSAGE.citation_id],
                    playbook_check_id="reconcile_billed_lines",
                )
            ],
        ),
        what_would_change_my_mind="One net payment after a reversal would lower the concern.",
        verification_guidance=[],
        guidance_not_used_reason="The passage informs the next step rather than the risk level.",
    )
    return draft.model_copy(update=changes)


Script = Callable[[DraftRequest], AssessmentDraft]


class FakeModel:
    """Returns scripted responses in order (the last one repeats), recording every request.
    A response may be a draft, an exception to raise, or a function of the request."""

    name = "fake-model-for-tests"

    def __init__(self, *responses: AssessmentDraft | Exception | Script) -> None:
        self._responses = list(responses)
        self.requests: list[DraftRequest] = []
        self.events: list[str] | None = None

    def draft(self, request: DraftRequest) -> AssessmentDraft:
        self.requests.append(request)
        if self.events is not None:
            self.events.append("model")
        response = self._responses.pop(0) if len(self._responses) > 1 else self._responses[0]
        if isinstance(response, Exception):
            raise response
        if isinstance(response, AssessmentDraft):
            return response
        return response(request)


def model_error() -> ModelCallError:
    return ModelCallError(FallbackReason.MODEL_ERROR, retryable=False)


class FakeKnowledge:
    """Returns one known passage as a keyword-only hit, recording each search."""

    def __init__(
        self, events: list[str] | None = None, *, passage: KnowledgePassage = PASSAGE
    ) -> None:
        self.requests: list[KnowledgeSearchRequest] = []
        self.events = events
        self.passage = passage

    def search(self, request: KnowledgeSearchRequest) -> KnowledgeSearchRead:
        self.requests.append(request)
        if self.events is not None:
            self.events.append("search")
        return KnowledgeSearchRead(
            status=SourceStatus.AVAILABLE,
            source_id="public_guidance",
            data=KnowledgeSearchResult(
                mode=RetrievalMode.KEYWORD_ONLY,
                bundle_version="test-bundle",
                passages=[KnowledgePassageHit(passage=self.passage, score=0.5, keyword_rank=1)],
                degraded_reason="embedding_not_configured",
            ),
        )

    def get_passage(self, passage_id: str) -> KnowledgePassageRead:
        raise NotImplementedError

    def list_cards(self) -> KnowledgeCardsRead:
        raise NotImplementedError
