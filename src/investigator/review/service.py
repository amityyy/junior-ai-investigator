"""Human review: finding verdicts, notes, case decisions, lane overrides and the records request.
Safety limits are enforced here at save time, so no screen can skip them."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from investigator.contracts.assessment_detail import AssessmentRecord
from investigator.contracts.cases import CaseDetail, CaseHold, Lane, ReviewStatus
from investigator.contracts.review import (
    AssessmentSnapshot,
    CaseNote,
    CaseReview,
    ClosureEligibility,
    DispositionRecord,
    DispositionRequest,
    DispositionSource,
    FindingDecision,
    FindingDecisionRequest,
    FindingVerdict,
    LaneOverride,
    LaneOverrideRequest,
    NoteCreate,
    RecordsRequestDraft,
    RecordsRequestOrigin,
    RecordsRequestSave,
    ReviewBlockReason,
)
from investigator.logging_config import log_event
from investigator.review.records_request import build_records_request
from investigator.review.repository import SqliteReviewRepository
from investigator.rules.safety import check_closure

LOCAL_REVIEWER = "Local investigator"

logger = logging.getLogger("investigator.review")

CaseLoader = Callable[[str], CaseDetail]
"""Loads the case as the assessment batch has it. Raises if the case or batch is missing."""

AssessmentLoader = Callable[[str, str], AssessmentRecord]
"""Loads one saved assessment version by case and assessment ID."""


class FindingNotFoundError(LookupError):
    """The assessment on screen has no finding with this ID. Nothing was saved."""


class StaleAssessmentError(Exception):
    """The investigator saw an assessment that is no longer current. Nothing was saved."""

    def __init__(self, expected: str, current: str) -> None:
        super().__init__(f"expected {expected}, current {current}")
        self.expected = expected
        self.current = current


class ReviewBlockedError(Exception):
    """A safety limit blocks this write. Nothing was saved."""

    def __init__(self, reason: ReviewBlockReason, message: str, holds: tuple[CaseHold, ...] = ()):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.holds = holds


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


class ReviewService:
    def __init__(
        self,
        load_case: CaseLoader,
        load_assessment: AssessmentLoader,
        repository: SqliteReviewRepository,
        *,
        reviewer: str = LOCAL_REVIEWER,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self._load_case = load_case
        self._load_assessment = load_assessment
        self._repository = repository
        self._reviewer = reviewer
        self._clock = clock

    def review(self, case_id: str) -> CaseReview:
        case = self._load_case(case_id)
        current = case.current_assessment.ref.assessment_id
        dispositions = self._repository.dispositions(case_id)
        override = self._repository.lane_override(case_id)
        return CaseReview(
            case_id=case_id,
            review_status=dispositions[0].status if dispositions else ReviewStatus.NOT_STARTED,
            current_assessment_id=current,
            closure=closure_eligibility(case),
            quick_review_eligible=_quick_review_eligible(case, override),
            lane_override=override,
            dispositions=dispositions,
            notes=self._repository.notes(case_id),
            finding_decisions=self._repository.finding_decisions(case_id, current),
        )

    def decide_finding(
        self, case_id: str, finding_id: str, request: FindingDecisionRequest
    ) -> FindingDecision:
        case = self._load_case(case_id)
        _check_current(case, request.expected_assessment_id, "decide_finding")
        record = self._load_assessment(case_id, request.expected_assessment_id)
        finding = next((item for item in record.findings if item.finding_id == finding_id), None)
        if finding is None:
            raise FindingNotFoundError(finding_id)
        # Keep the finding's text, so the verdict still reads correctly after a reassessment.
        decision = FindingDecision(
            finding_id=finding_id,
            case_id=case_id,
            verdict=request.verdict,
            reason=request.reason,
            finding_text=finding.text,
            assessment_id=record.summary.ref.assessment_id,
            assessment_digest=record.summary.ref.digest,
            decided_by=self._reviewer,
            decided_at=self._clock(),
        )
        with self._repository.write() as writer:
            writer.add_finding_decision(decision)
        log_event(
            logger,
            "review.finding_decided",
            case_id=case_id,
            finding_id=finding_id,
            verdict=decision.verdict,
            with_reason=decision.reason is not None,
            assessment_id=decision.assessment_id,
            assessment_kind=record.summary.ref.kind,
        )
        return decision

    def add_note(self, case_id: str, note: NoteCreate) -> CaseNote:
        case = self._load_case(case_id)
        # No stale check: a note is the investigator's report, so it only records which
        # assessment was current when it was written.
        with self._repository.write() as writer:
            saved = writer.add_note(
                case_id=case_id,
                text=note.text,
                assessment_id=case.current_assessment.ref.assessment_id,
                author=self._reviewer,
                created_at=self._clock(),
            )
        # The note's words stay in SQLite; the log records only that one was written.
        log_event(
            logger,
            "review.note_added",
            case_id=case_id,
            note_id=saved.note_id,
            assessment_id=saved.assessment_id,
        )
        return saved

    def decide(self, case_id: str, request: DispositionRequest) -> DispositionRecord:
        case = self._load_case(case_id)
        _check_current(case, request.expected_assessment_id, "decide")
        # The UI disables a blocked closure too, but this check is the one that counts:
        # a direct API call must not be able to close a case with a safety hold.
        if request.status is ReviewStatus.NO_FURTHER_SIU_WORK:
            closure = check_closure(case.holds)
            if not closure.allowed:
                raise _blocked(
                    case_id,
                    "decide",
                    ReviewBlockReason.CLOSURE_BLOCKED,
                    "No further SIU work is blocked: " + " ".join(closure.reasons),
                    closure.blocking_holds,
                )
        with self._repository.write() as writer:
            # Read the lane move inside the write lock, so a move saved a moment earlier
            # cannot be missed and the case closed from Quick review anyway.
            if request.source is DispositionSource.QUICK_REVIEW and not _quick_review_eligible(
                case, writer.lane_override(case_id)
            ):
                raise _blocked(
                    case_id,
                    "decide",
                    ReviewBlockReason.NOT_QUICK_REVIEW_ELIGIBLE,
                    f"Case {case_id} is not in Quick review; decide it on the case page.",
                    tuple(case.holds),
                )
            record = writer.add_disposition(
                case_id=case_id,
                status=request.status,
                reason=request.reason,
                source=request.source,
                assessment=_snapshot(case),
                decided_by=self._reviewer,
                decided_at=self._clock(),
            )
        # Pairs the human decision with what the AI said, to measure agreement later.
        log_event(
            logger,
            "review.disposition_saved",
            case_id=case_id,
            disposition_id=record.disposition_id,
            status=record.status,
            source=record.source,
            second_look=record.second_look,
            assessment_id=record.assessment.assessment_id,
            assessment_kind=record.assessment.kind,
            ai_risk_level=record.assessment.risk_level,
            ai_triage_call=record.assessment.triage_call,
            lane=case.lane,
        )
        return record

    def move_to_verify_next(self, case_id: str, request: LaneOverrideRequest) -> LaneOverride:
        case = self._load_case(case_id)
        _check_current(case, request.expected_assessment_id, "move_to_verify_next")
        with self._repository.write() as writer:
            if not _quick_review_eligible(case, writer.lane_override(case_id)):
                raise _blocked(
                    case_id,
                    "move_to_verify_next",
                    ReviewBlockReason.NOT_QUICK_REVIEW_ELIGIBLE,
                    f"Case {case_id} is not in Quick review, so it is already reviewed in full.",
                )
            override = LaneOverride(
                case_id=case_id,
                from_lane=Lane.QUICK_REVIEW,
                to_lane=Lane.VERIFY_NEXT,
                reason=request.reason,
                assessment_id=case.current_assessment.ref.assessment_id,
                decided_by=self._reviewer,
                decided_at=self._clock(),
            )
            writer.add_lane_override(override)
        log_event(
            logger,
            "review.lane_overridden",
            case_id=case_id,
            from_lane=override.from_lane,
            to_lane=override.to_lane,
            assessment_id=override.assessment_id,
            ai_triage_call=case.current_assessment.triage_call,
        )
        return override

    def records_request(self, case_id: str) -> RecordsRequestDraft:
        case = self._load_case(case_id)
        saved = self._repository.latest_records_request(case_id)
        # Version 0 means nothing is saved yet; the template is rebuilt from the current case.
        if saved is None:
            current = case.current_assessment.ref.assessment_id
            record = self._load_assessment(case_id, current)
            accepted_ids = {
                item.finding_id
                for item in self._repository.finding_decisions(case_id, current)
                if item.verdict is FindingVerdict.ACCEPTED
            }
            accepted = [item for item in record.findings if item.finding_id in accepted_ids]
            return RecordsRequestDraft(
                case_id=case_id,
                origin=RecordsRequestOrigin.TEMPLATE,
                version=0,
                assessment_id=current,
                body_markdown=build_records_request(
                    case, record, accepted, self._repository.notes(case_id)
                ),
            )
        return RecordsRequestDraft(
            case_id=case_id,
            origin=RecordsRequestOrigin.EDITED,
            version=saved.version,
            assessment_id=saved.assessment_id,
            body_markdown=saved.body,
            saved_by=saved.saved_by,
            saved_at=saved.saved_at,
        )

    def save_records_request(
        self, case_id: str, request: RecordsRequestSave
    ) -> RecordsRequestDraft:
        case = self._load_case(case_id)
        _check_current(case, request.expected_assessment_id, "save_records_request")
        with self._repository.write() as writer:
            saved = writer.add_records_request(
                case_id=case_id,
                body=request.body_markdown,
                assessment_id=request.expected_assessment_id,
                saved_by=self._reviewer,
                saved_at=self._clock(),
            )
        log_event(
            logger,
            "review.records_request_saved",
            case_id=case_id,
            version=saved.version,
            assessment_id=saved.assessment_id,
        )
        return RecordsRequestDraft(
            case_id=case_id,
            origin=RecordsRequestOrigin.EDITED,
            version=saved.version,
            assessment_id=saved.assessment_id,
            body_markdown=saved.body,
            saved_by=saved.saved_by,
            saved_at=saved.saved_at,
        )


def closure_eligibility(case: CaseDetail) -> ClosureEligibility:
    closure = check_closure(case.holds)
    return ClosureEligibility(allowed=closure.allowed, blocking_holds=list(closure.blocking_holds))


def _quick_review_eligible(case: CaseDetail, override: LaneOverride | None) -> bool:
    # The lane already reflects every safety limit; an investigator's move takes it out.
    return case.lane is Lane.QUICK_REVIEW and not case.holds and override is None


def _check_current(case: CaseDetail, expected: str, action: str) -> None:
    # Runs before any write is opened, so a stale request leaves the saved review untouched.
    current = case.current_assessment.ref.assessment_id
    if expected != current:
        log_event(
            logger,
            "review.stale_write_rejected",
            level=logging.WARNING,
            case_id=case.case_id,
            action=action,
            expected_assessment_id=expected,
            current_assessment_id=current,
        )
        raise StaleAssessmentError(expected=expected, current=current)


def _blocked(
    case_id: str,
    action: str,
    reason: ReviewBlockReason,
    message: str,
    holds: tuple[CaseHold, ...] = (),
) -> ReviewBlockedError:
    """Log a write a safety limit refused, then return the error for the caller to raise."""
    log_event(
        logger,
        "review.write_blocked",
        level=logging.WARNING,
        case_id=case_id,
        action=action,
        reason=reason,
        holds=[hold.code for hold in holds],
    )
    return ReviewBlockedError(reason, message, holds)


def _snapshot(case: CaseDetail) -> AssessmentSnapshot:
    summary = case.current_assessment
    return AssessmentSnapshot(
        assessment_id=summary.ref.assessment_id,
        digest=summary.ref.digest,
        kind=summary.ref.kind,
        risk_level=summary.risk_level,
        triage_call=summary.triage_call,
        first_step=summary.first_step,
    )
