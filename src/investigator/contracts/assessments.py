"""Assessment identity, judgment labels and batch provenance."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Annotated, Self

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from investigator.contracts.citations import CitationKind, CitationRef
from investigator.contracts.common import CaseId, ContractModel, ReasonCode

ASSESSMENT_ID_PATTERN = r"^asm_[A-Za-z0-9_-]{1,64}_v[1-9][0-9]{0,5}_[0-9a-f]{12}$"

AssessmentId = Annotated[str, StringConstraints(pattern=ASSESSMENT_ID_PATTERN)]
Sha256Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")


def make_assessment_id(case_id: str, version: int, digest: str) -> str:
    """Build the stable, human-readable ID that reviews and chat turns point at."""
    if version < 1:
        raise ValueError("assessment versions start at 1")
    if not _DIGEST_RE.fullmatch(digest):
        raise ValueError("digest must be a lowercase SHA-256 hex string")
    # 12 hex digits of the digest make each version's ID unique while staying readable.
    return f"asm_{case_id}_v{version}_{digest[:12]}"


class RiskLevel(StrEnum):
    """Review priority, not a fraud probability."""

    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    UNCERTAIN = "uncertain"


class TriageCall(StrEnum):
    LIKELY_FALSE_POSITIVE = "likely_false_positive"
    NEEDS_VERIFICATION = "needs_verification"
    LIKELY_GENUINE_CONCERN = "likely_genuine_concern"


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class AssessmentKind(StrEnum):
    AI_DRAFT = "ai_draft"
    RULES_ONLY_FALLBACK = "rules_only_fallback"


class BatchProvenance(StrEnum):
    """Where the assessments on screen came from, so the UI never passes one off as another."""

    REPLAY = "replay"
    """Committed, validated AI drafts generated earlier. Needs no model key."""

    GENERATED = "generated"
    """An AI batch generated locally with the reviewer's own model key."""

    FIXTURE = "fixture"
    """Hand-written test data for development. Never AI output."""


class AssessmentRef(ContractModel):
    """Pins a decision, chat turn or citation to one exact assessment version."""

    assessment_id: AssessmentId
    case_id: CaseId
    version: Annotated[int, Field(ge=1)]
    digest: Sha256Digest
    kind: AssessmentKind
    created_at: AwareDatetime

    @model_validator(mode="after")
    def _id_is_derived(self) -> Self:
        expected = make_assessment_id(self.case_id, self.version, self.digest)
        if self.assessment_id != expected:
            raise ValueError(f"assessment_id must be {expected!r}")
        return self


class AssessmentSummary(ContractModel):
    """The part of an assessment shown in the queue and at the top of a case."""

    ref: AssessmentRef
    risk_level: RiskLevel
    triage_call: TriageCall | None = None
    confidence: Confidence | None = None
    takeaway: Annotated[str, StringConstraints(min_length=1, max_length=400)]
    first_step: Annotated[str, StringConstraints(min_length=1, max_length=300)] | None = None
    citations: list[CitationRef] = Field(default_factory=list, max_length=20)
    fallback_reason: ReasonCode | None = None

    @model_validator(mode="after")
    def _kind_rules(self) -> Self:
        if self.ref.kind is AssessmentKind.AI_DRAFT:
            if self.triage_call is None or self.confidence is None:
                raise ValueError("an AI draft must include a triage_call and confidence")
            if self.fallback_reason is not None:
                raise ValueError("an AI draft must not have a fallback_reason")
        elif self.fallback_reason is None:
            raise ValueError("a rules-only fallback must say why the AI draft is unavailable")
        for citation in self.citations:
            if (
                citation.kind.is_case_bound
                and citation.kind is not CitationKind.TEAM_CONCLUSION
                and citation.case_id != self.ref.case_id
            ):
                raise ValueError(f"{citation.citation_id} belongs to a different case")
        return self


class AssessmentBatchInfo(ContractModel):
    batch_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
    provenance: BatchProvenance
    generated_at: AwareDatetime
    case_count: Annotated[int, Field(ge=0)]
    ai_draft_count: Annotated[int, Field(ge=0)]
    rules_only_fallback_count: Annotated[int, Field(ge=0)]
    model: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None = None

    @model_validator(mode="after")
    def _counts_and_model(self) -> Self:
        if self.ai_draft_count + self.rules_only_fallback_count != self.case_count:
            raise ValueError("AI drafts plus rules-only fallbacks must equal case_count")
        if self.provenance is BatchProvenance.FIXTURE and self.model is not None:
            raise ValueError("fixture batches are not model output and must not name a model")
        if (
            self.provenance is not BatchProvenance.FIXTURE
            and self.ai_draft_count > 0
            and self.model is None
        ):
            raise ValueError("a batch with AI drafts must record the model that produced them")
        return self
