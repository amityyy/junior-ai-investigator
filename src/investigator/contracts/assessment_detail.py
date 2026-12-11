"""The full AI assessment: the structured draft the model returns, the labels and checks the app
adds, and how a citation resolves. Drafts are validated in code before anyone sees them."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from investigator.contracts.assessments import (
    AssessmentBatchInfo,
    AssessmentSummary,
    Confidence,
    RiskLevel,
    TriageCall,
)
from investigator.contracts.cases import CaseHold, EvidenceItem, Lane
from investigator.contracts.citations import CitationKind, CitationRef
from investigator.contracts.common import ContractModel, ReasonCode, SourceStatus
from investigator.contracts.documents import DocumentPage
from investigator.contracts.knowledge import KnowledgePassage, RetrievalMode
from investigator.contracts.runtime import LiveAIStatus

ShortText = Annotated[str, StringConstraints(min_length=1, max_length=300)]
VersionLabel = Annotated[str, StringConstraints(min_length=1, max_length=64)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class SignalWeight(StrEnum):
    DRIVES_CALL = "drives_call"
    SUPPORTS = "supports"
    DISCOUNTED = "discounted"


class ThreadStrength(StrEnum):
    """How much a concern thread raises review priority after weighing its innocent
    explanation. The risk level follows the strongest thread (see assessments/validation.py)."""

    STRONG = "strong"
    MODERATE = "moderate"
    WEAK = "weak"


class HypothesisKind(StrEnum):
    CONCERNING = "concerning"
    LEGITIMATE = "legitimate"


class ActionType(StrEnum):
    ESCALATE_FOR_REVIEW = "escalate_for_review"
    REQUEST_RECORDS = "request_records"
    COMPLETE_REVIEW = "complete_review"


class GuidanceEffect(StrEnum):
    """Which part of the judgment a public passage changed or clarified."""

    SIGNAL_WEIGHT = "signal_weight"
    EXPLANATION = "explanation"
    PRIORITY = "priority"
    CONFIDENCE = "confidence"
    NEXT_CHECK = "next_check"


class SourceLabel(StrEnum):
    """Attached by the app from validated citations; the model can never set it."""

    SOURCE_BACKED = "source_backed"
    FROM_THE_DATA = "from_the_data"
    PROTOTYPE_ASSUMPTION = "prototype_assumption"


# Model-facing parts: plain strings and lists so the schema works with strict structured
# outputs. Limits and citation rules are enforced by assessments/validation.py instead.
class DraftSignalWeighting(ContractModel):
    signal: str
    weight: SignalWeight
    reason: str
    evidence_ids: list[str]


class DraftConcernThread(ContractModel):
    """Signals the AI reads together as one possible concern, with what they suggest together,
    the innocent explanation that could account for all of them, and the deciding record."""

    title: str
    signals: list[str]
    reading: str
    innocent_explanation: str
    deciding_record: str
    strength: ThreadStrength
    evidence_ids: list[str]


class DraftHypothesis(ContractModel):
    kind: HypothesisKind
    explanation: str
    evidence_for: list[str]
    evidence_against: list[str]
    guidance_ids: list[str]
    deciding_record: str


class DraftArgument(ContractModel):
    text: str
    evidence_ids: list[str]


class DraftFinding(ContractModel):
    text: str
    evidence_ids: list[str]


class DraftStep(ContractModel):
    text: str
    evidence_ids: list[str]
    guidance_ids: list[str]
    playbook_check_id: str | None


class DraftAction(ContractModel):
    action_type: ActionType
    steps: list[DraftStep]


class DraftGuidanceLink(ContractModel):
    observation_id: str
    passage_id: str
    affects: GuidanceEffect
    effect: str


class AssessmentDraft(ContractModel):
    """Exactly what the model returns, in the order it writes it: the analysis first, then the
    call it supports. Concern threads combine the weighed signals; hypotheses are ranked, best
    fit first."""

    signal_weighting: list[DraftSignalWeighting]
    concern_threads: list[DraftConcernThread]
    findings: list[DraftFinding]
    hypotheses: list[DraftHypothesis]
    case_for: DraftArgument
    case_against: DraftArgument
    verification_guidance: list[DraftGuidanceLink]
    guidance_not_used_reason: str | None
    risk_level: RiskLevel
    triage_call: TriageCall
    confidence: Confidence
    confidence_reason: str
    takeaway: str
    recommended_action: DraftAction
    what_would_change_my_mind: str


class LabeledFinding(ContractModel):
    """An interpretation the investigator can accept or reject by ``finding_id``."""

    finding_id: Annotated[str, StringConstraints(pattern=r"^f[1-9]$")]
    text: ShortText
    evidence: list[CitationRef] = Field(min_length=1, max_length=8)
    label: SourceLabel


class LabeledStep(ContractModel):
    text: ShortText
    evidence: list[CitationRef] = Field(default_factory=list, max_length=8)
    label: SourceLabel
    playbook_check_id: Annotated[str, StringConstraints(max_length=64)] | None = None
    # Steps a safety hold requires come first and are not written by the model.
    required_by_hold: bool = False


class RuleComparison(ContractModel):
    """A simple counting rule's band next to the assessed risk, kept for evaluation only: it
    never sets the lane and the workspace does not show it as a second judge."""

    baseline_risk: RiskLevel
    assessed_risk: RiskLevel
    agrees: bool
    baseline_reasons: list[ShortText] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def _agreement(self) -> Self:
        if self.agrees != (self.baseline_risk is self.assessed_risk):
            raise ValueError("agrees must say whether the two risk levels match")
        return self


class GuidanceRetrieval(ContractModel):
    """What public guidance search returned for this case, before the model ran."""

    status: SourceStatus
    reason_code: ReasonCode | None = None
    mode: RetrievalMode | None = None
    queries: list[Annotated[str, StringConstraints(max_length=200)]] = Field(max_length=4)
    passages: list[KnowledgePassage] = Field(default_factory=list, max_length=5)
    bundle_version: VersionLabel | None = None

    @model_validator(mode="after")
    def _status_rules(self) -> Self:
        available = self.status is SourceStatus.AVAILABLE
        if available != bool(self.passages):
            raise ValueError("only an available retrieval carries passages")
        if available != (self.mode is not None):
            raise ValueError("only an available retrieval has a mode")
        # Hybrid needs no explanation; keyword-only and every non-available result do.
        needs_reason = not available or self.mode is RetrievalMode.KEYWORD_ONLY
        if needs_reason != (self.reason_code is not None):
            raise ValueError("a reason_code explains every non-available or keyword-only result")
        return self


class AssessmentVersions(ContractModel):
    """Everything that, if changed, makes a saved assessment out of date."""

    prompt_version: VersionLabel
    draft_schema_version: VersionLabel
    playbook_version: VersionLabel
    referral_fingerprint: Sha256
    knowledge_bundle_version: VersionLabel | None
    knowledge_corpus_sha256: Sha256 | None
    signal_guide_id: Annotated[str, StringConstraints(pattern=r"^guide_[0-9a-f]{12}$")] | None = (
        None
    )
    """The batch's signal guide this draft read; None for a draft made without one."""


class AssessmentRecord(ContractModel):
    """One saved assessment version. ``draft`` is None for a rules-only fallback."""

    summary: AssessmentSummary
    lane: Lane
    holds: list[CaseHold] = Field(default_factory=list, max_length=10)
    rule_comparison: RuleComparison
    draft: AssessmentDraft | None
    findings: list[LabeledFinding] = Field(default_factory=list, max_length=3)
    steps: list[LabeledStep] = Field(min_length=1, max_length=6)
    evidence: list[EvidenceItem] = Field(min_length=1)
    # Uploaded pages a reassessment read; investigator-supplied, never verified.
    document_pages: list[DocumentPage] = Field(default_factory=list, max_length=20)
    guidance: GuidanceRetrieval
    versions: AssessmentVersions
    model: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None
    generated_at: AwareDatetime

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        case_id = self.summary.ref.case_id
        is_draft = self.draft is not None
        if is_draft != (self.summary.fallback_reason is None):
            raise ValueError("only a rules-only fallback has no draft")
        if is_draft and self.model is None:
            raise ValueError("an AI draft must name the model that wrote it")
        if self.lane is Lane.QUICK_REVIEW and self.holds:
            raise ValueError("a case with a safety hold cannot be in Quick review")
        if self.rule_comparison.assessed_risk is not self.summary.risk_level:
            raise ValueError("the rule comparison must use the assessed risk")
        if any(item.citation.case_id != case_id for item in self.evidence):
            raise ValueError("evidence must belong to this case")
        return self


class AssessmentDetail(ContractModel):
    """A saved assessment as the API serves it, with the batch it came from."""

    assessment: AssessmentRecord
    batch: AssessmentBatchInfo
    live_ai: LiveAIStatus


class CitationResolution(ContractModel):
    """What a citation opens: a supplied field (E), an uploaded page (D) or a public passage (K)."""

    citation: CitationRef
    evidence: EvidenceItem | None = None
    document_page: DocumentPage | None = None
    passage: KnowledgePassage | None = None

    @model_validator(mode="after")
    def _one_target(self) -> Self:
        expected = {
            CitationKind.CASE_EVIDENCE: self.evidence,
            CitationKind.DOCUMENT: self.document_page,
            CitationKind.PUBLIC_GUIDANCE: self.passage,
        }
        if self.citation.kind not in expected or expected[self.citation.kind] is None:
            raise ValueError(f"a {self.citation.kind.value} citation must include its target")
        if sum(target is not None for target in expected.values()) != 1:
            raise ValueError("a citation resolves to exactly one target")
        return self
