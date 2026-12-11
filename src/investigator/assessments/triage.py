"""Batch triage: write (or reuse) the batch's signal guide, then for each case retrieve guidance,
ask the model, check the draft, retry once, then fall back to the labeled rules-only template.
Safety limits apply only after validation."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime

from investigator.assessments.build import (
    DRAFT_SCHEMA_VERSION,
    build_ai_record,
    build_fallback_record,
)
from investigator.assessments.events import elapsed_ms as _elapsed_ms
from investigator.assessments.events import log_assessment, log_attempt_failed
from investigator.assessments.evidence_pack import build_pack
from investigator.assessments.guide_writer import write_signal_guide
from investigator.assessments.model import AssessmentModel, FallbackReason, ModelCallError
from investigator.assessments.playbook import PLAYBOOK_VERSION
from investigator.assessments.prompt import PROMPT_VERSION, build_request, with_feedback
from investigator.assessments.retrieval import retrieve_guidance
from investigator.assessments.signal_context import BatchSignals
from investigator.assessments.validation import DraftRejectedError, check_draft
from investigator.contracts.assessment_detail import (
    AssessmentRecord,
    AssessmentVersions,
    GuidanceRetrieval,
)
from investigator.contracts.assessments import AssessmentBatchInfo, AssessmentKind, BatchProvenance
from investigator.contracts.common import SourceAvailability, SourceKind, SourceStatus
from investigator.contracts.knowledge import PUBLIC_GUIDANCE_SOURCE_ID
from investigator.contracts.signal_guide import SignalGuide, SignalGuideNote
from investigator.knowledge.bundle import CorpusFingerprint
from investigator.knowledge.reader import KnowledgeReader
from investigator.logging_config import log_event
from investigator.rules.report import BaselineReport, CaseBaseline
from investigator.sources.registry import SourceRegistry, default_source_registry

DEFAULT_CONCURRENCY = 4
# One retry: enough for a transient error or a fixable draft without hiding a real problem.
MAX_ATTEMPTS = 2

logger = logging.getLogger("investigator.assessments")


@dataclass(frozen=True, slots=True)
class TriageBatch:
    info: AssessmentBatchInfo
    records: tuple[AssessmentRecord, ...]
    guide: SignalGuide


def guidance_source(guidance: GuidanceRetrieval) -> SourceAvailability:
    """Public guidance as one more source, with what this case's search actually returned."""
    return SourceAvailability(
        source_id=PUBLIC_GUIDANCE_SOURCE_ID,
        kind=SourceKind.PUBLIC_GUIDANCE,
        display_name="Public guidance",
        status=guidance.status,
        reason_code=guidance.reason_code if guidance.status is not SourceStatus.AVAILABLE else None,
    )


class Triage:
    def __init__(
        self,
        *,
        model: AssessmentModel,
        knowledge: KnowledgeReader | None,
        corpus: CorpusFingerprint | None,
        registry: SourceRegistry | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC).replace(microsecond=0),
    ) -> None:
        self._model = model
        self._knowledge = knowledge
        self._corpus = corpus
        self._registry = registry or default_source_registry()
        self._clock = clock

    def run(
        self,
        report: BaselineReport,
        *,
        case_ids: Sequence[str] | None = None,
        concurrency: int = DEFAULT_CONCURRENCY,
        guide: SignalGuide | None = None,
        notes: Sequence[SignalGuideNote] = (),
    ) -> TriageBatch:
        """Assess every case (or ``case_ids``). Without a ``guide``, the model first writes one
        from the batch's facts and any investigator ``notes``; with one, every case reads it."""
        cases = [report.get(case_id) for case_id in case_ids] if case_ids else list(report.cases)
        started = time.perf_counter()
        generated_at = self._clock()
        signals = BatchSignals(report.batch)
        if guide is None:
            guide = write_signal_guide(self._model, signals.facts(), notes, clock=self._clock)
        versions = self.versions(report.batch.fingerprint, guide)
        # Bounded parallelism keeps within provider rate limits; map preserves case order.
        with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
            records = tuple(
                pool.map(
                    lambda case: self.assess(case, versions, generated_at, signals, guide),
                    cases,
                )
            )
        drafts = sum(r.summary.ref.kind is AssessmentKind.AI_DRAFT for r in records)
        info = AssessmentBatchInfo(
            batch_id=f"batch_{generated_at:%Y%m%dT%H%M%SZ}_{report.batch.fingerprint[:8]}",
            provenance=BatchProvenance.GENERATED,
            generated_at=generated_at,
            case_count=len(records),
            ai_draft_count=drafts,
            rules_only_fallback_count=len(records) - drafts,
            model=self._model.name if drafts else None,
        )
        log_event(
            logger,
            "assessment.batch_completed",
            batch_id=info.batch_id,
            case_count=info.case_count,
            ai_draft_count=info.ai_draft_count,
            rules_only_fallback_count=info.rules_only_fallback_count,
            rules_disagreement_count=sum(not r.rule_comparison.agrees for r in records),
            signal_guide_id=guide.guide_id,
            model=self._model.name,
            concurrency=concurrency,
            duration_ms=_elapsed_ms(started),
        )
        return TriageBatch(info=info, records=records, guide=guide)

    def assess(
        self,
        case: CaseBaseline,
        versions: AssessmentVersions,
        generated_at: datetime,
        signals: BatchSignals,
        guide: SignalGuide | None,
    ) -> AssessmentRecord:
        started = time.perf_counter()
        record, attempts = self._assess(case, versions, generated_at, signals, guide)
        log_assessment(
            "assessment.case_completed",
            record,
            attempts=attempts,
            duration_ms=_elapsed_ms(started),
        )
        return record

    def _assess(
        self,
        case: CaseBaseline,
        versions: AssessmentVersions,
        generated_at: datetime,
        signals: BatchSignals,
        guide: SignalGuide | None,
    ) -> tuple[AssessmentRecord, int]:
        # Retrieval comes first so the model weighs guidance with the evidence, not after.
        guidance = retrieve_guidance(case, self._knowledge, signals)
        sources = (*self._registry.list(), guidance_source(guidance))
        pack = build_pack(case, sources, signals=signals, guide=guide)
        request = build_request(pack, guidance)
        reason = FallbackReason.INVALID_MODEL_OUTPUT
        attempt = 0
        for attempt in range(1, MAX_ATTEMPTS + 1):
            started = time.perf_counter()
            try:
                draft = self._model.draft(request)
                check_draft(draft, pack, guidance)
            except ModelCallError as exc:
                reason = exc.reason
                log_attempt_failed(
                    "assessment.attempt_failed",
                    case.case_id,
                    attempt,
                    exc.reason,
                    started,
                    retryable=exc.retryable,
                )
                if not exc.retryable:
                    break
                continue
            except DraftRejectedError as exc:
                reason = FallbackReason.INVALID_MODEL_OUTPUT
                # Problems name fields, citation IDs and counts only, never case text.
                log_attempt_failed(
                    "assessment.attempt_failed",
                    case.case_id,
                    attempt,
                    reason,
                    started,
                    retryable=True,
                    problems=exc.problems[:3],
                )
                # The retry is told what failed, so it can fix the draft instead of guessing.
                request = with_feedback(request, exc.problems)
                continue
            record = build_ai_record(
                pack,
                guidance,
                draft,
                model=self._model.name,
                versions=versions,
                generated_at=generated_at,
            )
            return record, attempt
        fallback = build_fallback_record(
            pack, guidance, reason, versions=versions, generated_at=generated_at
        )
        return fallback, attempt

    def versions(
        self, referral_fingerprint: str, guide: SignalGuide | None = None
    ) -> AssessmentVersions:
        return AssessmentVersions(
            prompt_version=PROMPT_VERSION,
            draft_schema_version=DRAFT_SCHEMA_VERSION,
            playbook_version=PLAYBOOK_VERSION,
            referral_fingerprint=referral_fingerprint,
            knowledge_bundle_version=self._corpus.bundle_version if self._corpus else None,
            knowledge_corpus_sha256=self._corpus.corpus_sha256 if self._corpus else None,
            signal_guide_id=guide.guide_id if guide else None,
        )
