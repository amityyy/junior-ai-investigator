"""Batch triage: for each case, retrieve guidance, ask the model, check the draft, retry once,
then fall back to the labeled rules-only template. Safety limits apply only after validation."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime

from investigator.assessments.build import (
    DRAFT_SCHEMA_VERSION,
    build_ai_record,
    build_fallback_record,
)
from investigator.assessments.evidence_pack import build_pack
from investigator.assessments.model import AssessmentModel, FallbackReason, ModelCallError
from investigator.assessments.playbook import PLAYBOOK_VERSION
from investigator.assessments.prompt import PROMPT_VERSION, build_request
from investigator.assessments.retrieval import retrieve_guidance
from investigator.assessments.validation import DraftRejectedError, check_draft
from investigator.contracts.assessment_detail import (
    AssessmentRecord,
    AssessmentVersions,
    GuidanceRetrieval,
)
from investigator.contracts.assessments import AssessmentBatchInfo, AssessmentKind, BatchProvenance
from investigator.contracts.common import SourceAvailability, SourceKind, SourceStatus
from investigator.contracts.knowledge import PUBLIC_GUIDANCE_SOURCE_ID
from investigator.knowledge.bundle import CorpusFingerprint
from investigator.knowledge.reader import KnowledgeReader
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
    ) -> TriageBatch:
        cases = [report.get(case_id) for case_id in case_ids] if case_ids else list(report.cases)
        generated_at = self._clock()
        versions = self.versions(report.batch.fingerprint)
        # Bounded parallelism keeps within provider rate limits; map preserves case order.
        with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
            records = tuple(pool.map(lambda case: self.assess(case, versions, generated_at), cases))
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
        return TriageBatch(info=info, records=records)

    def assess(
        self, case: CaseBaseline, versions: AssessmentVersions, generated_at: datetime
    ) -> AssessmentRecord:
        # Retrieval comes first so the model weighs guidance with the evidence, not after.
        guidance = retrieve_guidance(case, self._knowledge)
        sources = (*self._registry.list(), guidance_source(guidance))
        pack = build_pack(case, sources)
        request = build_request(pack, guidance)
        reason = FallbackReason.INVALID_MODEL_OUTPUT
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                draft = self._model.draft(request)
                check_draft(draft, pack, guidance)
            except ModelCallError as exc:
                reason = exc.reason
                logger.warning("%s attempt %d: %s", case.case_id, attempt, exc.reason.value)
                if not exc.retryable:
                    break
                continue
            except DraftRejectedError as exc:
                reason = FallbackReason.INVALID_MODEL_OUTPUT
                # Problems name fields, citation IDs and counts only, never case text.
                logger.warning(
                    "%s attempt %d: draft rejected: %s",
                    case.case_id,
                    attempt,
                    "; ".join(exc.problems[:3]),
                )
                continue
            return build_ai_record(
                pack,
                guidance,
                draft,
                model=self._model.name,
                versions=versions,
                generated_at=generated_at,
            )
        return build_fallback_record(
            pack, guidance, reason, versions=versions, generated_at=generated_at
        )

    def versions(self, referral_fingerprint: str) -> AssessmentVersions:
        return AssessmentVersions(
            prompt_version=PROMPT_VERSION,
            draft_schema_version=DRAFT_SCHEMA_VERSION,
            playbook_version=PLAYBOOK_VERSION,
            referral_fingerprint=referral_fingerprint,
            knowledge_bundle_version=self._corpus.bundle_version if self._corpus else None,
            knowledge_corpus_sha256=self._corpus.corpus_sha256 if self._corpus else None,
        )
