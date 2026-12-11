"""Serves the queue, cases, saved assessments and citations from the loaded batch. Opening or
browsing never calls the model; a batch that no longer matches the referral file is not shown."""

from __future__ import annotations

from collections.abc import Callable

from investigator.assessments.reader import (
    AssessmentNotFoundError,
    AssessmentsNotReadyError,
    CaseNotFoundError,
    CitationNotFoundError,
)
from investigator.assessments.signal_context import BatchSignals
from investigator.assessments.signal_rows import case_signals
from investigator.assessments.store import AssessmentStore, StoredBatch
from investigator.assessments.triage import guidance_source
from investigator.contracts.assessment_detail import (
    AssessmentDetail,
    AssessmentRecord,
    CitationResolution,
    SignalWeight,
    ThreadStrength,
)
from investigator.contracts.assessments import RiskLevel
from investigator.contracts.cases import (
    CaseDetail,
    Lane,
    LaneCount,
    QueueItem,
    QueueResponse,
    ReviewStatus,
)
from investigator.contracts.citations import (
    CitationKind,
    CitationRef,
    InvalidCitationIdError,
    parse_citation_id,
)
from investigator.contracts.common import KnownReasonCode, SourceAvailability, SourceStatus
from investigator.contracts.knowledge import KnowledgePassage
from investigator.contracts.runtime import AssessmentBatchRead, LiveAIStatus
from investigator.documents.service import (
    CaseDocumentReader,
    DocumentNotFoundError,
    PageNotFoundError,
)
from investigator.referrals import (
    Referral,
    ReferralBatch,
    ReferralBatchError,
    ReferralField,
    ReferralNotFoundError,
    ReferralReader,
    evidence_items,
)
from investigator.sources.registry import (
    INVESTIGATOR_UPLOAD_SOURCE_ID,
    SourceRegistry,
    default_source_registry,
)

SOURCE_ID = "assessment_batch"
STALE_BATCH = "stale_batch"

# Most urgent first. Within a risk level, the case with the stronger concern thread leads, then
# the one whose call rests on more signals, so the fullest patterns come first. Confidence is not
# used: it barely separates cases (see the report). Every ordering input is the AI's own reading.
_RISK_ORDER = {RiskLevel.HIGH: 0, RiskLevel.MODERATE: 1, RiskLevel.UNCERTAIN: 2, RiskLevel.LOW: 3}
_THREAD_ORDER = {ThreadStrength.STRONG: 0, ThreadStrength.MODERATE: 1, ThreadStrength.WEAK: 2}


class SnapshotAssessmentReader:
    def __init__(
        self,
        store: AssessmentStore,
        referrals: ReferralReader,
        *,
        documents: CaseDocumentReader | None = None,
        registry: SourceRegistry | None = None,
        chat_passage: Callable[[str, str], KnowledgePassage | None] | None = None,
    ) -> None:
        self._store = store
        self._referrals = referrals
        self._documents = documents
        self._registry = registry or default_source_registry()
        self._chat_passage = chat_passage

    def batch_status(self) -> AssessmentBatchRead:
        stored = self._store.current_batch()
        if stored is None:
            return _unavailable(KnownReasonCode.NOT_GENERATED)
        try:
            fingerprint = self._referrals.read_batch().fingerprint
        except ReferralBatchError:
            return AssessmentBatchRead(
                status=SourceStatus.ERROR,
                source_id=SOURCE_ID,
                reason_code=KnownReasonCode.READ_FAILED,
            )
        if fingerprint != stored.referral_fingerprint:
            return _unavailable(STALE_BATCH)
        return AssessmentBatchRead(
            status=SourceStatus.AVAILABLE, source_id=SOURCE_ID, data=stored.info
        )

    def get_queue(self, live_ai: LiveAIStatus) -> QueueResponse:
        stored, referrals = self._current()
        records = {
            r.summary.ref.case_id: r for r in self._store.current_records(stored.info.batch_id)
        }
        signals = BatchSignals(referrals)
        items = sorted(
            (
                self._queue_item(record, referrals.get(case_id), signals)
                for case_id, record in records.items()
            ),
            key=lambda item: (
                _RISK_ORDER[item.assessment.risk_level],
                _strongest_thread(records[item.case_id]),
                -_relied_on(records[item.case_id]),
                item.case_id,
            ),
        )
        return QueueResponse(
            batch=stored.info,
            live_ai=live_ai,
            lane_counts=[
                LaneCount(lane=lane, count=sum(item.lane is lane for item in items))
                for lane in Lane
            ],
            items=items,
        )

    def get_case(self, case_id: str, live_ai: LiveAIStatus) -> CaseDetail:
        stored, referrals = self._current()
        referral = _referral(referrals, case_id)
        record = self._latest(stored, case_id)
        return CaseDetail(
            case_id=case_id,
            claim_number=referral.claim_number,
            care_type=_care_type(referral),
            lane=record.lane,
            review_status=ReviewStatus.NOT_STARTED,
            rule_baseline_risk=record.rule_comparison.baseline_risk,
            current_assessment=record.summary,
            holds=record.holds,
            signals=case_signals(referral, record, BatchSignals(referrals)),
            evidence=evidence_items(referral),
            sources=self._sources(case_id, record),
            batch=stored.info,
            live_ai=live_ai,
        )

    def get_assessment(
        self, case_id: str, assessment_id: str, live_ai: LiveAIStatus
    ) -> AssessmentDetail:
        stored, referrals = self._current()
        _referral(referrals, case_id)
        for record in self._store.case_records(stored.info.batch_id, case_id):
            if record.summary.ref.assessment_id == assessment_id:
                return AssessmentDetail(assessment=record, batch=stored.info, live_ai=live_ai)
        raise AssessmentNotFoundError(assessment_id)

    def resolve_citation(self, case_id: str, citation_id: str) -> CitationResolution:
        stored, referrals = self._current()
        referral = _referral(referrals, case_id)
        try:
            parsed = parse_citation_id(citation_id)
        except InvalidCitationIdError:
            raise CitationNotFoundError(citation_id) from None
        # Case-bound citations must name this case; a K citation must have been retrieved for it.
        if parsed.kind is CitationKind.CASE_EVIDENCE and parsed.case_id == case_id:
            for item in evidence_items(referral):
                if item.citation.citation_id == citation_id:
                    return CitationResolution(citation=item.citation, evidence=item)
        if parsed.kind is CitationKind.DOCUMENT and parsed.case_id == case_id and self._documents:
            try:
                page = self._documents.read_excerpt(
                    case_id, parsed.parts["document_id"], parsed.parts["locator"]
                )
            except (DocumentNotFoundError, PageNotFoundError):
                raise CitationNotFoundError(citation_id) from None
            return CitationResolution(citation=page.citation, document_page=page)
        if parsed.kind is CitationKind.PUBLIC_GUIDANCE:
            for record in self._store.case_records(stored.info.batch_id, case_id):
                for passage in record.guidance.passages:
                    if passage.citation_id == citation_id:
                        return _guidance_citation(passage)
            if self._chat_passage is not None:
                chat_passage = self._chat_passage(case_id, citation_id)
                if chat_passage is not None:
                    return _guidance_citation(chat_passage)
        raise CitationNotFoundError(citation_id)

    def _current(self) -> tuple[StoredBatch, ReferralBatch]:
        stored = self._store.current_batch()
        if stored is None:
            raise AssessmentsNotReadyError("no assessment batch is loaded")
        try:
            referrals = self._referrals.read_batch()
        except ReferralBatchError:
            raise AssessmentsNotReadyError("the referral file cannot be read") from None
        # Saved drafts describe the evidence they were made from; changed data needs a new batch.
        if referrals.fingerprint != stored.referral_fingerprint:
            raise AssessmentsNotReadyError("the loaded batch does not match the referral file")
        return stored, referrals

    def _latest(self, stored: StoredBatch, case_id: str) -> AssessmentRecord:
        records = self._store.case_records(stored.info.batch_id, case_id)
        if not records:
            raise CaseNotFoundError(case_id)
        return records[-1]

    def _queue_item(
        self, record: AssessmentRecord, referral: Referral, signals: BatchSignals
    ) -> QueueItem:
        return QueueItem(
            case_id=referral.case_id,
            care_type=_care_type(referral),
            claim_amount_cents=referral.claim_amount_cents,
            lane=record.lane,
            review_status=ReviewStatus.NOT_STARTED,
            rule_baseline_risk=record.rule_comparison.baseline_risk,
            assessment=record.summary,
            holds=record.holds,
            signals=case_signals(referral, record, signals),
        )

    def _sources(self, case_id: str, record: AssessmentRecord) -> list[SourceAvailability]:
        return case_sources(self._registry, self._documents, case_id, record)


def case_sources(
    registry: SourceRegistry,
    documents: CaseDocumentReader | None,
    case_id: str,
    record: AssessmentRecord,
) -> list[SourceAvailability]:
    """Registered sources with live upload status and this version's guidance retrieval."""
    sources = []
    for source in registry.list():
        if source.source_id == INVESTIGATOR_UPLOAD_SOURCE_ID and documents:
            # Uploads can arrive after the batch ran, so ask the document store now.
            read = documents.list_documents(case_id)
            reason = read.reason_code if read.status is not SourceStatus.AVAILABLE else None
            source = source.model_copy(update={"status": read.status, "reason_code": reason})
        sources.append(source)
    return [*sources, guidance_source(record.guidance)]


def _referral(referrals: ReferralBatch, case_id: str) -> Referral:
    try:
        return referrals.get(case_id)
    except ReferralNotFoundError:
        raise CaseNotFoundError(case_id) from None


def _care_type(referral: Referral) -> str:
    raw = referral.field(ReferralField.CARE_TYPE).raw
    return (referral.care_type or raw or "Unknown care type")[:200]


def _unavailable(reason: str) -> AssessmentBatchRead:
    return AssessmentBatchRead(
        status=SourceStatus.UNAVAILABLE, source_id=SOURCE_ID, reason_code=reason
    )


def _strongest_thread(record: AssessmentRecord) -> int:
    threads = record.draft.concern_threads if record.draft else []
    return min((_THREAD_ORDER[t.strength] for t in threads), default=len(_THREAD_ORDER))


def _relied_on(record: AssessmentRecord) -> int:
    weights = record.draft.signal_weighting if record.draft else []
    return sum(w.weight is not SignalWeight.DISCOUNTED for w in weights)


def _guidance_citation(passage: KnowledgePassage) -> CitationResolution:
    citation = CitationRef(
        citation_id=passage.citation_id,
        kind=CitationKind.PUBLIC_GUIDANCE,
        label=f"{passage.source.publisher}: {passage.locator}"[:200],
    )
    return CitationResolution(citation=citation, passage=passage)
