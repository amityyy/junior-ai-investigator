"""Case conversation and reassessment. Questions are answered about one exact saved assessment;
reassessment adds a new version and a thread marker. Neither changes the case's review status."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime

from investigator.assessments.build import DRAFT_SCHEMA_VERSION, build_ai_record
from investigator.assessments.events import elapsed_ms, log_assessment, log_attempt_failed
from investigator.assessments.evidence_pack import build_pack
from investigator.assessments.model import AssessmentModel, FallbackReason, ModelCallError
from investigator.assessments.playbook import PLAYBOOK_VERSION
from investigator.assessments.prompt import (
    PROMPT_VERSION,
    REASSESS_NOTE,
    build_request,
    with_feedback,
)
from investigator.assessments.reader import (
    AssessmentNotFoundError,
    AssessmentsNotReadyError,
    CaseNotFoundError,
)
from investigator.assessments.retrieval import retrieve_guidance
from investigator.assessments.signal_context import BatchSignals
from investigator.assessments.snapshot import case_sources
from investigator.assessments.store import AssessmentStore, AssessmentVersionConflict, StoredBatch
from investigator.assessments.validation import DraftRejectedError, check_draft
from investigator.contracts.assessment_detail import AssessmentRecord, AssessmentVersions
from investigator.contracts.citations import CitationKind, CitationRef, parse_citation_id
from investigator.contracts.conversation import (
    AssessmentHistory,
    ChatMessage,
    ChatRequest,
    ChatThread,
    ChatTurn,
    MessageRole,
    ReassessResult,
    ReplyDraft,
)
from investigator.contracts.documents import DocumentPage
from investigator.contracts.runtime import LiveAIStatus
from investigator.contracts.signal_guide import SignalGuide
from investigator.conversation.model import ChatModel
from investigator.conversation.prompt import CHAT_INSTRUCTIONS, chat_input, with_reply_feedback
from investigator.conversation.review_context import review_brief
from investigator.conversation.store import ChatStore
from investigator.conversation.tools import ReviewContext, ToolBox, no_review_context
from investigator.conversation.validation import ReplyRejectedError, check_reply
from investigator.documents.service import DocumentService
from investigator.knowledge.bundle import CorpusFingerprint
from investigator.knowledge.reader import KnowledgeReader
from investigator.logging_config import log_event
from investigator.referrals import (
    ReferralBatch,
    ReferralBatchError,
    ReferralNotFoundError,
    ReferralReader,
    evidence_label,
)
from investigator.rules import evaluate_case
from investigator.sources.registry import default_source_registry

# One retry, as in batch triage: enough for a transient error without hiding a real problem.
MAX_ATTEMPTS = 2
# A reassessment reads at most this many uploaded pages, newest documents last.
MAX_DOCUMENT_PAGES = 20
_PLACEHOLDER_ID = "msg-1"

logger = logging.getLogger("investigator.conversation")


class LiveAIUnavailableError(RuntimeError):
    """No model is configured; saved assessments and the thread stay readable."""


class ConversationFailedError(RuntimeError):
    def __init__(self, reason: FallbackReason) -> None:
        super().__init__(reason.value)
        self.reason = reason


class StaleAssessmentError(RuntimeError):
    def __init__(self, current_assessment_id: str) -> None:
        super().__init__(current_assessment_id)
        self.current_assessment_id = current_assessment_id


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


class ConversationService:
    def __init__(
        self,
        *,
        chats: ChatStore,
        assessments: AssessmentStore,
        referrals: ReferralReader,
        documents: DocumentService | None,
        knowledge: KnowledgeReader | None,
        corpus: CorpusFingerprint | None,
        chat_model: ChatModel | None,
        assessment_model: AssessmentModel | None,
        review_context: ReviewContext = no_review_context,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self._chats = chats
        self._assessments = assessments
        self._referrals = referrals
        self._documents = documents
        self._knowledge = knowledge
        self._corpus = corpus
        self._chat_model = chat_model
        self._assessment_model = assessment_model
        self._review_context = review_context
        self._clock = clock
        self._registry = default_source_registry()

    def thread(self, case_id: str, live_ai: LiveAIStatus) -> ChatThread:
        self._case(case_id)
        return ChatThread(case_id=case_id, messages=self._chats.messages(case_id), live_ai=live_ai)

    def history(self, case_id: str) -> AssessmentHistory:
        _, stored = self._case(case_id)
        versions = self._assessments.case_records(stored.info.batch_id, case_id)
        if not versions:
            raise CaseNotFoundError(case_id)
        return AssessmentHistory(case_id=case_id, versions=[r.summary for r in versions])

    def ask(self, case_id: str, request: ChatRequest) -> ChatTurn:
        referrals, stored = self._case(case_id)
        versions = self._assessments.case_records(stored.info.batch_id, case_id)
        # The ID must name a saved version of this case; another case's ID is simply not found.
        record = next(
            (r for r in versions if r.summary.ref.assessment_id == request.assessment_id), None
        )
        if record is None:
            raise AssessmentNotFoundError(request.assessment_id)
        attached = [self._attached(case_id, document_id) for document_id in request.document_ids]
        if self._chat_model is None:
            raise LiveAIUnavailableError
        case = evaluate_case(referrals, case_id)
        sources = case_sources(self._registry, self._documents, case_id, record)
        history = self._chats.messages(case_id)
        input_items = chat_input(
            record, versions[-1].summary.ref.version, history, attached, request.message
        )
        allowed = _assessment_citations(record)
        reason = FallbackReason.INVALID_MODEL_OUTPUT
        started = time.perf_counter()
        attempt = 0
        turn_items = input_items
        signals = BatchSignals(referrals)
        guide = self._assessments.signal_guide(stored.info.batch_id)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            tools = ToolBox(
                pack=build_pack(case, tuple(sources), signals=signals, guide=guide),
                sources=sources,
                documents=self._documents,
                knowledge=self._knowledge,
                review_context=self._review_context,
            )
            attempt_started = time.perf_counter()
            try:
                draft = self._chat_model.reply(CHAT_INSTRUCTIONS, turn_items, tools)
                check_reply(draft, case_id=case_id, allowed_ids=allowed | tools.readable_ids)
            except ModelCallError as exc:
                reason = exc.reason
                log_attempt_failed(
                    "conversation.attempt_failed",
                    case_id,
                    attempt,
                    exc.reason,
                    attempt_started,
                    retryable=exc.retryable,
                )
                if not exc.retryable:
                    break
                continue
            except ReplyRejectedError as exc:
                reason = FallbackReason.INVALID_MODEL_OUTPUT
                log_attempt_failed(
                    "conversation.attempt_failed",
                    case_id,
                    attempt,
                    reason,
                    attempt_started,
                    retryable=True,
                    problems=exc.problems[:3],
                )
                turn_items = with_reply_feedback(input_items, exc.problems)
                continue
            turn = self._save_turn(case_id, request, record, draft, tools)
            log_event(
                logger,
                "conversation.turn_completed",
                case_id=case_id,
                assessment_id=request.assessment_id,
                is_current_version=record is versions[-1],
                response_kind=draft.kind,
                citation_count=len(turn.reply.citations),
                citation_kinds=sorted({c.kind for c in turn.reply.citations}),
                tool_calls=tools.calls,
                sources_checked=[s.source_id for s in turn.reply.sources_checked],
                documents_attached=len(request.document_ids),
                attempts=attempt,
                model=self._chat_model.name,
                duration_ms=elapsed_ms(started),
            )
            return turn
        # Nothing is saved, so the investigator can retry the same question.
        log_event(
            logger,
            "conversation.turn_failed",
            level=logging.WARNING,
            case_id=case_id,
            assessment_id=request.assessment_id,
            reason=reason,
            attempts=attempt,
            duration_ms=elapsed_ms(started),
        )
        raise ConversationFailedError(reason)

    def reassess(self, case_id: str, expected_assessment_id: str) -> ReassessResult:
        referrals, stored = self._case(case_id)
        versions = self._assessments.case_records(stored.info.batch_id, case_id)
        if not versions:
            raise CaseNotFoundError(case_id)
        current = versions[-1]
        if current.summary.ref.assessment_id != expected_assessment_id:
            raise _stale(case_id, expected_assessment_id, current.summary.ref.assessment_id)
        if self._assessment_model is None:
            raise LiveAIUnavailableError
        started = time.perf_counter()
        case = evaluate_case(referrals, case_id)
        signals = BatchSignals(referrals)
        # The batch's guide, so a reassessment reads the signals the same way the batch did.
        guide = self._assessments.signal_guide(stored.info.batch_id)
        guidance = retrieve_guidance(case, self._knowledge, signals)
        sources = case_sources(self._registry, self._documents, case_id, current)
        pack = build_pack(
            case, tuple(sources), self._uploaded_pages(case_id), signals=signals, guide=guide
        )
        previous = (
            f"\nPrevious version v{current.summary.ref.version}: risk "
            f"{current.summary.risk_level.value}; takeaway: {current.summary.takeaway}\n"
        )
        # The investigator's verdicts and notes inform the new version without becoming evidence.
        brief = review_brief(self._review_context(case_id))
        request = build_request(pack, guidance, extra_instructions=REASSESS_NOTE + previous + brief)
        reason = FallbackReason.INVALID_MODEL_OUTPUT
        attempt = 0
        for attempt in range(1, MAX_ATTEMPTS + 1):
            attempt_started = time.perf_counter()
            try:
                draft = self._assessment_model.draft(request)
                check_draft(draft, pack, guidance)
            except ModelCallError as exc:
                reason = exc.reason
                log_attempt_failed(
                    "assessment.reassess_attempt_failed",
                    case_id,
                    attempt,
                    exc.reason,
                    attempt_started,
                    retryable=exc.retryable,
                )
                if not exc.retryable:
                    break
                continue
            except DraftRejectedError as exc:
                reason = FallbackReason.INVALID_MODEL_OUTPUT
                log_attempt_failed(
                    "assessment.reassess_attempt_failed",
                    case_id,
                    attempt,
                    reason,
                    attempt_started,
                    retryable=True,
                    problems=exc.problems[:3],
                )
                request = with_feedback(request, exc.problems)
                continue
            record = build_ai_record(
                pack,
                guidance,
                draft,
                model=self._assessment_model.name,
                versions=self._versions(referrals, guide),
                generated_at=self._clock(),
                version=current.summary.ref.version + 1,
            )
            result = self._save_version(case_id, stored, current, record)
            log_assessment(
                "assessment.reassessed",
                record,
                previous_assessment_id=current.summary.ref.assessment_id,
                previous_risk_level=current.summary.risk_level,
                document_pages=len(pack.documents),
                attempts=attempt,
                duration_ms=elapsed_ms(started),
            )
            return result
        # The current version stays; a failed reassessment never replaces it with a fallback.
        log_event(
            logger,
            "assessment.reassess_failed",
            level=logging.WARNING,
            case_id=case_id,
            assessment_id=current.summary.ref.assessment_id,
            reason=reason,
            attempts=attempt,
            duration_ms=elapsed_ms(started),
        )
        raise ConversationFailedError(reason)

    def _case(self, case_id: str) -> tuple[ReferralBatch, StoredBatch]:
        stored = self._assessments.current_batch()
        if stored is None:
            raise AssessmentsNotReadyError("no assessment batch is loaded")
        try:
            referrals = self._referrals.read_batch()
            referrals.get(case_id)
        except ReferralBatchError:
            raise AssessmentsNotReadyError("the referral file cannot be read") from None
        except ReferralNotFoundError:
            raise CaseNotFoundError(case_id) from None
        if referrals.fingerprint != stored.referral_fingerprint:
            raise AssessmentsNotReadyError("the loaded batch does not match the referral file")
        return referrals, stored

    def _attached(self, case_id: str, document_id: str) -> dict[str, object]:
        if self._documents is None:
            raise AssessmentNotFoundError(document_id)
        # Raises DocumentNotFoundError for a document of another case.
        detail = self._documents.get_document(case_id, document_id)
        return {
            "document_id": document_id,
            "title": detail.document.title,
            "pages": detail.document.page_count,
            "extraction_status": detail.document.extraction_status.value,
            "warnings": [warning.message for warning in detail.document.warnings],
        }

    def _uploaded_pages(self, case_id: str) -> tuple[DocumentPage, ...]:
        if self._documents is None:
            return ()
        listing = self._documents.list_documents(case_id)
        pages: list[DocumentPage] = []
        for document in listing.data or []:
            if document.mentions_only_other_claim_numbers:
                continue
            for number in range(1, document.page_count + 1):
                page = self._documents.read_page(case_id, document.document_id, number)
                if page.text:
                    pages.append(page)
        return tuple(pages[-MAX_DOCUMENT_PAGES:])

    def _versions(self, referrals: ReferralBatch, guide: SignalGuide | None) -> AssessmentVersions:
        return AssessmentVersions(
            # Marked so a reassessment is never mistaken for a replayable batch draft.
            prompt_version=f"{PROMPT_VERSION}+reassess",
            draft_schema_version=DRAFT_SCHEMA_VERSION,
            playbook_version=PLAYBOOK_VERSION,
            referral_fingerprint=referrals.fingerprint,
            knowledge_bundle_version=self._corpus.bundle_version if self._corpus else None,
            knowledge_corpus_sha256=self._corpus.corpus_sha256 if self._corpus else None,
            signal_guide_id=guide.guide_id if guide else None,
        )

    def _save_turn(
        self,
        case_id: str,
        request: ChatRequest,
        record: AssessmentRecord,
        draft: ReplyDraft,
        tools: ToolBox,
    ) -> ChatTurn:
        now = self._clock()
        question = ChatMessage(
            message_id=_PLACEHOLDER_ID,
            role=MessageRole.INVESTIGATOR,
            text=request.message,
            assessment_id=request.assessment_id,
            document_ids=request.document_ids,
            created_at=now,
        )
        reply = ChatMessage(
            message_id=_PLACEHOLDER_ID,
            role=MessageRole.ASSISTANT,
            text=draft.message,
            assessment_id=request.assessment_id,
            reply_kind=draft.kind,
            citations=[_citation(cid, record, tools) for cid in dict.fromkeys(draft.citation_ids)],
            suggested_step=draft.suggested_step,
            sources_checked=list(tools.checked.values())[:10],
            created_at=now,
        )
        passages = {p.citation_id: p for p in record.guidance.passages} | tools.passages
        saved_question, saved_reply = self._chats.append(
            case_id, [question, reply], passages=passages
        )
        return ChatTurn(question=saved_question, reply=saved_reply)

    def _save_version(
        self, case_id: str, stored: StoredBatch, current: AssessmentRecord, record: AssessmentRecord
    ) -> ReassessResult:
        old, new = current.summary, record.summary
        marker = ChatMessage(
            message_id=_PLACEHOLDER_ID,
            role=MessageRole.MARKER,
            text=(
                f"Assessment v{old.ref.version} -> v{new.ref.version}: risk "
                f"{old.risk_level.value} -> {new.risk_level.value}. {new.takeaway}"
            )[:2000],
            assessment_id=new.ref.assessment_id,
            created_at=record.generated_at,
        )
        try:
            with self._assessments.write_version(
                stored.info.batch_id, record, expected_assessment_id=old.ref.assessment_id
            ) as conn:
                [saved] = self._chats.append_in_transaction(conn, case_id, [marker])
        except AssessmentVersionConflict as exc:
            raise _stale(case_id, old.ref.assessment_id, exc.current_assessment_id) from exc
        return ReassessResult(previous=old, current=new, marker=saved)


def _stale(case_id: str, expected: str, current: str) -> StaleAssessmentError:
    log_event(
        logger,
        "assessment.reassess_stale",
        level=logging.WARNING,
        case_id=case_id,
        expected_assessment_id=expected,
        current_assessment_id=current,
    )
    return StaleAssessmentError(current)


def _assessment_citations(record: AssessmentRecord) -> set[str]:
    """Every citation the saved version used, which a reply may cite when explaining it."""
    ids = {c.citation_id for c in record.summary.citations}
    ids |= {c.citation_id for step in record.steps for c in step.evidence}
    ids |= {c.citation_id for finding in record.findings for c in finding.evidence}
    ids |= {item.citation.citation_id for item in record.evidence}
    ids |= {page.citation.citation_id for page in record.document_pages}
    ids |= {passage.citation_id for passage in record.guidance.passages}
    return ids


def _citation(citation_id: str, record: AssessmentRecord, tools: ToolBox) -> CitationRef:
    parsed = parse_citation_id(citation_id)
    label = citation_id
    if parsed.kind is CitationKind.PUBLIC_GUIDANCE:
        passages = {p.citation_id: p for p in record.guidance.passages} | tools.passages
        passage = passages.get(citation_id)
        label = (
            f"{passage.source.publisher}: {passage.heading or passage.locator}"
            if passage
            else citation_id
        )
    elif parsed.kind is CitationKind.DOCUMENT:
        pages = {p.citation.citation_id: p for p in record.document_pages} | tools.pages
        page = pages.get(citation_id)
        label = f"{page.citation.label} (investigator-supplied)" if page else citation_id
    else:
        item = next((e for e in record.evidence if e.citation.citation_id == citation_id), None)
        label = evidence_label(item) if item else citation_id
    return CitationRef(
        citation_id=citation_id, kind=parsed.kind, label=label[:200], case_id=parsed.case_id
    )
