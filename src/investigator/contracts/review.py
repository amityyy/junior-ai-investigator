"""Human review records: notes, the case decision (disposition) and the records-request draft.
The investigator owns these; the AI and chat never write them."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from investigator.contracts.assessments import (
    AssessmentId,
    AssessmentKind,
    RiskLevel,
    Sha256Digest,
    TriageCall,
)
from investigator.contracts.cases import CaseHold, Lane, ReviewStatus
from investigator.contracts.citations import CitationId, investigator_note_citation
from investigator.contracts.common import CaseId, ContractModel

NOTE_ID_PATTERN = r"^note-[1-9][0-9]{0,5}$"
DISPOSITION_ID_PATTERN = r"^disp-[1-9][0-9]{0,5}$"
# Same format as ``LabeledFinding.finding_id``: f1 to f9 within one assessment version.
FINDING_ID_PATTERN = r"^f[1-9]$"

NoteId = Annotated[str, StringConstraints(pattern=NOTE_ID_PATTERN)]
DispositionId = Annotated[str, StringConstraints(pattern=DISPOSITION_ID_PATTERN)]
FindingId = Annotated[str, StringConstraints(pattern=FINDING_ID_PATTERN)]
NoteText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
ReasonText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]
PersonName = Annotated[str, StringConstraints(min_length=1, max_length=100)]
DraftText = Annotated[str, StringConstraints(min_length=1, max_length=20000)]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=300)]

# Statuses an investigator can choose. ``not_started`` is the absence of a decision.
DECISION_STATUSES = frozenset(
    {
        ReviewStatus.AWAITING_EVIDENCE,
        ReviewStatus.ESCALATED_FOR_REVIEW,
        ReviewStatus.NO_FURTHER_SIU_WORK,
    }
)


class DispositionSource(StrEnum):
    """Which screen saved the decision. Both save the same record."""

    CASE_DETAIL = "case_detail"
    QUICK_REVIEW = "quick_review"


class ReviewBlockReason(StrEnum):
    """Why the server refused a review write (``review_blocked``, HTTP 409)."""

    CLOSURE_BLOCKED = "closure_blocked"
    NOT_QUICK_REVIEW_ELIGIBLE = "not_quick_review_eligible"


class FindingVerdict(StrEnum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class FindingDecisionRequest(ContractModel):
    """Accept or reject one AI interpretation of the assessment on screen."""

    expected_assessment_id: AssessmentId
    verdict: FindingVerdict
    reason: ReasonText | None = None
    """Required when rejecting, so the next reassessment knows what was wrong."""

    @model_validator(mode="after")
    def _reason_when_rejecting(self) -> Self:
        if self.verdict is FindingVerdict.REJECTED and self.reason is None:
            raise ValueError("give a short reason when rejecting a finding")
        return self


class FindingDecision(ContractModel):
    """The investigator's verdict on one finding. The finding text is kept as it was shown."""

    finding_id: FindingId
    case_id: CaseId
    verdict: FindingVerdict
    reason: ReasonText | None = None
    finding_text: ShortText
    assessment_id: AssessmentId
    assessment_digest: Sha256Digest
    decided_by: PersonName
    decided_at: AwareDatetime

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.verdict is FindingVerdict.REJECTED and self.reason is None:
            raise ValueError("a rejected finding records the reason")
        if self.assessment_id.split("_v")[0] != f"asm_{self.case_id}":
            raise ValueError("the finding's assessment belongs to another case")
        return self


class NoteCreate(ContractModel):
    text: NoteText


class CaseNote(ContractModel):
    """An investigator's report. It is never evidence that clears a flag."""

    note_id: NoteId
    citation_id: CitationId
    case_id: CaseId
    text: NoteText
    assessment_id: AssessmentId
    """The assessment on screen when the note was written."""
    author: PersonName
    created_at: AwareDatetime

    @model_validator(mode="after")
    def _citation_matches(self) -> Self:
        if self.citation_id != investigator_note_citation(self.case_id, self.note_id):
            raise ValueError(f"citation_id must be N:{self.case_id}:{self.note_id}")
        return self


class DispositionRequest(ContractModel):
    """Names the assessment the investigator saw, so a decision never lands on a newer one."""

    expected_assessment_id: AssessmentId
    status: ReviewStatus
    reason: ReasonText
    source: DispositionSource = DispositionSource.CASE_DETAIL
    confirmed: bool = False
    """Required for ``no_further_siu_work``: the investigator confirmed the closure."""

    @model_validator(mode="after")
    def _decision_rules(self) -> Self:
        if self.status not in DECISION_STATUSES:
            raise ValueError(
                "choose awaiting_evidence, escalated_for_review or no_further_siu_work"
            )
        if self.status is ReviewStatus.NO_FURTHER_SIU_WORK and not self.confirmed:
            raise ValueError("closing a case needs explicit confirmation")
        if self.source is DispositionSource.QUICK_REVIEW and (
            self.status is not ReviewStatus.NO_FURTHER_SIU_WORK
        ):
            raise ValueError("Quick review saves closures; use a lane override to move a case")
        return self


class AssessmentSnapshot(ContractModel):
    """The AI's original call, kept with the decision so later versions cannot rewrite it."""

    assessment_id: AssessmentId
    digest: Sha256Digest
    kind: AssessmentKind
    risk_level: RiskLevel
    triage_call: TriageCall | None = None
    first_step: ShortText | None = None


class DispositionRecord(ContractModel):
    disposition_id: DispositionId
    case_id: CaseId
    status: ReviewStatus
    reason: ReasonText
    source: DispositionSource
    second_look: bool
    """Every 10th Quick review closure is marked for a supervisor's second look."""
    assessment: AssessmentSnapshot
    decided_by: PersonName
    decided_at: AwareDatetime

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.status not in DECISION_STATUSES:
            raise ValueError("a recorded decision cannot be not_started")
        if self.assessment.assessment_id.split("_v")[0] != f"asm_{self.case_id}":
            raise ValueError("the decision's assessment belongs to another case")
        if self.second_look and self.source is not DispositionSource.QUICK_REVIEW:
            raise ValueError("only Quick review closures are sampled for a second look")
        return self


class ClosureEligibility(ContractModel):
    """Whether ``no_further_siu_work`` can be saved, decided by the backend's safety limits."""

    allowed: bool
    blocking_holds: list[CaseHold] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def _reasons_given(self) -> Self:
        if self.allowed == bool(self.blocking_holds):
            raise ValueError("a blocked closure lists its holds; an allowed one lists none")
        return self


class LaneOverrideRequest(ContractModel):
    """Move a Quick review case to Verify next. Humans can only make review stricter."""

    expected_assessment_id: AssessmentId
    reason: ReasonText


class LaneOverride(ContractModel):
    case_id: CaseId
    from_lane: Lane
    to_lane: Lane
    reason: ReasonText
    assessment_id: AssessmentId
    decided_by: PersonName
    decided_at: AwareDatetime

    @model_validator(mode="after")
    def _only_stricter(self) -> Self:
        if (self.from_lane, self.to_lane) != (Lane.QUICK_REVIEW, Lane.VERIFY_NEXT):
            raise ValueError(
                "an investigator can only move a case from Quick review to Verify next"
            )
        return self


class CaseReview(ContractModel):
    """Everything the review forms need. Newest first."""

    case_id: CaseId
    review_status: ReviewStatus
    current_assessment_id: AssessmentId
    closure: ClosureEligibility
    quick_review_eligible: bool
    lane_override: LaneOverride | None = None
    dispositions: list[DispositionRecord] = Field(default_factory=list)
    notes: list[CaseNote] = Field(default_factory=list)
    finding_decisions: list[FindingDecision] = Field(default_factory=list, max_length=9)
    """The latest verdict on each finding of the current assessment."""

    @model_validator(mode="after")
    def _status_follows_latest_decision(self) -> Self:
        latest = self.dispositions[0].status if self.dispositions else ReviewStatus.NOT_STARTED
        if self.review_status is not latest:
            raise ValueError("review_status must be the latest decision's status")
        owners = [item.case_id for item in self.dispositions]
        owners += [note.case_id for note in self.notes]
        owners += [item.case_id for item in self.finding_decisions]
        if self.lane_override is not None:
            owners.append(self.lane_override.case_id)
        if any(owner != self.case_id for owner in owners):
            raise ValueError("review records belong to a different case")
        if self.quick_review_eligible and self.lane_override is not None:
            raise ValueError("a case moved to Verify next is not Quick review eligible")
        findings = [item.finding_id for item in self.finding_decisions]
        if len(findings) != len(set(findings)):
            raise ValueError("list only the latest verdict per finding")
        if any(item.assessment_id != self.current_assessment_id for item in self.finding_decisions):
            raise ValueError("finding verdicts shown must be on the current assessment")
        return self


class RecordsRequestOrigin(StrEnum):
    TEMPLATE = "template"
    """Filled by code from the case; not yet edited or saved."""
    EDITED = "edited"


class RecordsRequestSave(ContractModel):
    expected_assessment_id: AssessmentId
    body_markdown: DraftText


class RecordsRequestDraft(ContractModel):
    """An editable records request. Nothing is sent from the app."""

    case_id: CaseId
    origin: RecordsRequestOrigin
    version: Annotated[int, Field(ge=0)]
    """0 for the unsaved template; each save adds a version."""
    assessment_id: AssessmentId
    body_markdown: DraftText
    saved_by: PersonName | None = None
    saved_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _origin_rules(self) -> Self:
        saved = self.saved_by is not None and self.saved_at is not None
        if self.origin is RecordsRequestOrigin.TEMPLATE and (self.version != 0 or saved):
            raise ValueError("an unsaved template has version 0 and no saver")
        if self.origin is RecordsRequestOrigin.EDITED and (self.version < 1 or not saved):
            raise ValueError("a saved draft has a version and records who saved it")
        return self
