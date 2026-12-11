"""Queue rows and the case detail header: the shapes the investigator workspace renders."""

from __future__ import annotations

from collections import Counter
from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, StringConstraints, model_validator

from investigator.contracts.assessments import AssessmentBatchInfo, AssessmentSummary, RiskLevel
from investigator.contracts.citations import CitationId, CitationKind, CitationRef
from investigator.contracts.common import CaseId, ContractModel, SourceAvailability
from investigator.contracts.runtime import LiveAIStatus

ShortText = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class Lane(StrEnum):
    PRIORITY_REVIEW = "priority_review"
    VERIFY_NEXT = "verify_next"
    QUICK_REVIEW = "quick_review"


class ReviewStatus(StrEnum):
    """Human-owned case status. Only an investigator's confirmed action changes it."""

    NOT_STARTED = "not_started"
    AWAITING_EVIDENCE = "awaiting_evidence"
    ESCALATED_FOR_REVIEW = "escalated_for_review"
    NO_FURTHER_SIU_WORK = "no_further_siu_work"


class HoldCode(StrEnum):
    """Safety limits that keep a case out of Quick review whatever the AI says."""

    SHARED_CLAIM_NUMBER = "shared_claim_number"
    MISSING_REQUIRED_INPUT = "missing_required_input"
    AI_RULES_DISAGREEMENT = "ai_rules_disagreement"


class CaseHold(ContractModel):
    code: HoldCode
    message: ShortText
    related_case_ids: list[CaseId] = Field(default_factory=list, max_length=20)


class EvidenceValueStatus(StrEnum):
    PRESENT = "present"
    MISSING = "missing"
    INVALID = "invalid"


Supplied = str | int | float | bool | None


class ChecklistLevel(StrEnum):
    """How the rule checklist reads one signal. A set integrity or shared-contact flag counts
    like an elevated number: either alone makes the checklist at least Moderate."""

    ELEVATED = "elevated"
    WATCH = "watch"
    NORMAL = "normal"
    CONTEXT_ONLY = "context_only"
    UNKNOWN = "unknown"


class CaseSignal(ContractModel):
    """One screening signal with its supplied value and the checklist's reading. The same ten
    signals, in the same order, on every case, so cases can be compared side by side."""

    field: ShortText
    label: ShortText
    value: Supplied
    value_status: EvidenceValueStatus
    level: ChecklistLevel
    watch_at: float | None
    elevated_at: float | None
    """This care setting's cutoffs for a scored number; None for flags and context."""
    citation_id: CitationId

    @model_validator(mode="after")
    def _value_matches_status(self) -> Self:
        if self.value_status is EvidenceValueStatus.MISSING and self.value is not None:
            raise ValueError("a missing value must be null, never a placeholder such as 0")
        if self.value_status is not EvidenceValueStatus.PRESENT and self.level not in (
            ChecklistLevel.UNKNOWN,
            ChecklistLevel.CONTEXT_ONLY,
        ):
            raise ValueError("the checklist cannot score a missing or invalid value")
        if (self.watch_at is None) != (self.elevated_at is None):
            raise ValueError("a scored signal has both cutoffs")
        return self


class QueueItem(ContractModel):
    case_id: CaseId
    care_type: ShortText
    claim_amount_cents: Annotated[int, Field(ge=0)] | None
    """Context only, never used to rank a case. None when the amount is missing or invalid."""
    lane: Lane
    review_status: ReviewStatus
    rule_baseline_risk: RiskLevel
    assessment: AssessmentSummary
    holds: list[CaseHold] = Field(default_factory=list, max_length=10)
    signals: list[CaseSignal] = Field(max_length=16)

    @model_validator(mode="after")
    def _assessment_is_for_this_case(self) -> Self:
        if self.assessment.ref.case_id != self.case_id:
            raise ValueError("queue row shows an assessment from another case")
        # Safety limits override the AI: a held case can never be quick-closed.
        if self.lane is Lane.QUICK_REVIEW and self.holds:
            raise ValueError("a case with a safety hold cannot be in Quick review")
        return self


class LaneCount(ContractModel):
    lane: Lane
    count: Annotated[int, Field(ge=0)]


class QueueResponse(ContractModel):
    batch: AssessmentBatchInfo
    live_ai: LiveAIStatus
    lane_counts: list[LaneCount]
    items: list[QueueItem]

    @model_validator(mode="after")
    def _counts_match_items(self) -> Self:
        case_ids = [item.case_id for item in self.items]
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("queue contains the same case more than once")
        lanes = [count.lane for count in self.lane_counts]
        if sorted(lanes) != sorted(Lane):
            raise ValueError("lane_counts must list every lane exactly once")
        actual = Counter(item.lane for item in self.items)
        for count in self.lane_counts:
            if actual[count.lane] != count.count:
                raise ValueError(f"lane count for {count.lane.value} does not match the items")
        return self


class EvidenceItem(ContractModel):
    """One supplied field as the investigator sees it, linked to its original source."""

    citation: CitationRef
    label: ShortText
    value: Supplied
    value_status: EvidenceValueStatus

    @model_validator(mode="after")
    def _value_matches_status(self) -> Self:
        if self.citation.kind is not CitationKind.CASE_EVIDENCE:
            raise ValueError("evidence items cite supplied case fields (E citations)")
        if self.value_status is EvidenceValueStatus.PRESENT and self.value is None:
            raise ValueError("a present value cannot be null")
        # Showing 0 for a missing value would hide that the input needs checking.
        if self.value_status is EvidenceValueStatus.MISSING and self.value is not None:
            raise ValueError("a missing value must be null, never a placeholder such as 0")
        return self


class CaseDetail(ContractModel):
    case_id: CaseId
    claim_number: ShortText
    care_type: ShortText
    lane: Lane
    review_status: ReviewStatus
    rule_baseline_risk: RiskLevel
    current_assessment: AssessmentSummary
    holds: list[CaseHold] = Field(default_factory=list, max_length=10)
    signals: list[CaseSignal] = Field(max_length=16)
    evidence: list[EvidenceItem]
    sources: list[SourceAvailability]
    batch: AssessmentBatchInfo
    live_ai: LiveAIStatus

    @model_validator(mode="after")
    def _everything_belongs_to_this_case(self) -> Self:
        if self.current_assessment.ref.case_id != self.case_id:
            raise ValueError("current_assessment belongs to a different case")
        for item in self.evidence:
            if item.citation.case_id != self.case_id:
                raise ValueError(f"{item.citation.citation_id} belongs to a different case")
        for signal in self.signals:
            if not signal.citation_id.startswith(f"E:{self.case_id}:"):
                raise ValueError(f"{signal.citation_id} belongs to a different case")
        source_ids = [source.source_id for source in self.sources]
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("each source may appear only once")
        return self
