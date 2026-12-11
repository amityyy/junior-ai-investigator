from __future__ import annotations

from typing import Any

import pytest

from investigator.assessments.evidence_pack import build_pack
from investigator.assessments.signal_context import BatchSignals
from investigator.assessments.triage import guidance_source
from investigator.assessments.validation import DraftRejectedError, check_draft
from investigator.contracts.assessment_detail import (
    ActionType,
    DraftAction,
    DraftArgument,
    DraftFinding,
    DraftSignalWeighting,
    GuidanceRetrieval,
    HypothesisKind,
    SignalWeight,
    ThreadStrength,
)
from investigator.contracts.assessments import Confidence, RiskLevel, TriageCall
from investigator.contracts.common import SourceStatus
from investigator.contracts.knowledge import RetrievalMode
from investigator.referrals import ReferralField
from investigator.rules import BaselineReport, evaluate_batch
from tests.builders import batch_of, row
from tests.unit.assessments.fakes import PASSAGE, draft_for

GUIDANCE = GuidanceRetrieval(
    status=SourceStatus.AVAILABLE,
    reason_code="embedding_not_configured",
    mode=RetrievalMode.KEYWORD_ONLY,
    queries=["duplicate claim"],
    passages=[PASSAGE],
)
BASE = draft_for("C9002")


def _problems(report: BaselineReport, case_id: str, **changes: Any) -> str:
    pack = build_pack(
        report.get(case_id), (guidance_source(GUIDANCE),), signals=BatchSignals(report.batch)
    )
    try:
        check_draft(draft_for(case_id, **changes), pack, GUIDANCE)
    except DraftRejectedError as exc:
        return str(exc)
    return ""


def _step_citing(guidance_id: str) -> DraftAction:
    step = BASE.recommended_action.steps[0].model_copy(update={"guidance_ids": [guidance_id]})
    return DraftAction(action_type=ActionType.REQUEST_RECORDS, steps=[step])


def test_a_well_formed_draft_passes(report: BaselineReport) -> None:
    assert _problems(report, "C9002") == ""


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        (
            {"case_for": DraftArgument(text="x", evidence_ids=["E:C9001:weekly_visit_frequency"])},
            "not present evidence on this case",
        ),
        (
            {
                "findings": [
                    DraftFinding(text="Guidance says so.", evidence_ids=[PASSAGE.citation_id])
                ]
            },
            "must cite case evidence (E)",
        ),
        ({"recommended_action": _step_citing("K:never-retrieved")}, "this search did not return"),
        ({"signal_weighting": BASE.signal_weighting[:1]}, "at least two pieces of evidence"),
        (
            {"risk_level": RiskLevel.LOW, "triage_call": TriageCall.LIKELY_FALSE_POSITIVE},
            "must mark duplicate_service_billed as discounted",
        ),
        (
            {"hypotheses": [h for h in BASE.hypotheses if h.kind is HypothesisKind.CONCERNING]},
            "one concerning and one legitimate",
        ),
        (
            {
                "findings": [
                    DraftFinding(
                        text="14 weekly visits is high.",
                        evidence_ids=["E:C9002:weekly_visit_frequency"],
                    )
                ]
            },
            "numbers not in the evidence: 14",
        ),
        ({"takeaway": "Fraud occurred on this claim."}, "conclusion the AI may not draw"),
        (
            {"what_would_change_my_mind": "Duplicate billing was confirmed by the provider."},
            "conclusion the AI may not draw",
        ),
        (
            {"verification_guidance": [], "guidance_not_used_reason": None},
            "guidance_not_used_reason",
        ),
        (
            {
                "case_for": DraftArgument(
                    text="duplicate_service_billed, weekly_visit_frequency",
                    evidence_ids=["E:C9002:duplicate_service_billed"],
                )
            },
            "case_for uses the field name duplicate_service_billed",
        ),
    ],
    ids=[
        "other-case-evidence",
        "guidance-as-fact",
        "unretrieved-passage",
        "high-with-one-citation",
        "low-without-discounting",
        "no-legitimate-hypothesis",
        "invented-number",
        "fraud-conclusion",
        "confirmed-billing",
        "unexplained-unused-guidance",
        "field-names-instead-of-words",
    ],
)
def test_rejects_unsafe_or_unsupported_drafts(
    report: BaselineReport, changes: dict[str, Any], problem: str
) -> None:
    assert problem in _problems(report, "C9002", **changes)


def test_a_conditional_is_not_a_conclusion(report: BaselineReport) -> None:
    text = "If duplicate billing is confirmed by payment records, the priority would rise."

    assert _problems(report, "C9002", what_would_change_my_mind=text) == ""


@pytest.mark.parametrize(
    ("risk", "call", "concern_first", "problem"),
    [
        (
            RiskLevel.HIGH,
            TriageCall.LIKELY_GENUINE_CONCERN,
            False,
            "a high call with a legitimate hypothesis ranked first must be needs_verification",
        ),
        (
            RiskLevel.HIGH,
            TriageCall.NEEDS_VERIFICATION,
            True,
            "a high call with a concerning hypothesis ranked first must be likely_genuine_concern",
        ),
        (
            RiskLevel.MODERATE,
            TriageCall.LIKELY_GENUINE_CONCERN,
            True,
            "must be needs_verification, not likely_genuine_concern",
        ),
        (RiskLevel.HIGH, TriageCall.LIKELY_GENUINE_CONCERN, True, ""),
    ],
    ids=[
        "concern-label-without-concern-first",
        "verify-label-with-concern-first",
        "moderate",
        "ok",
    ],
)
def test_the_call_follows_the_risk_level_and_the_best_fit_hypothesis(
    report: BaselineReport, risk: RiskLevel, call: TriageCall, concern_first: bool, problem: str
) -> None:
    hypotheses = list(reversed(BASE.hypotheses)) if concern_first else BASE.hypotheses

    problems = _problems(report, "C9002", risk_level=risk, triage_call=call, hypotheses=hypotheses)

    assert problem in problems if problem else problems == ""


def test_confidence_is_never_high_while_a_needed_value_is_missing(report: BaselineReport) -> None:
    missing = "confidence cannot be high while a value the call needs is missing"

    assert missing in _problems(report, "C9011", confidence=Confidence.HIGH)  # blank visits
    assert _problems(report, "C9002", confidence=Confidence.HIGH) == ""


def test_an_ordinary_word_that_is_also_a_column_name_is_allowed(report: BaselineReport) -> None:
    text = "A state licensing record for the agency would lower the concern."

    assert _problems(report, "C9002", what_would_change_my_mind=text) == ""


@pytest.mark.parametrize(
    ("case_id", "statement", "grounded"),
    [
        ("C9002", "Billing is 50% of the peer average.", False),
        ("C9002", "Billing is below the peer average.", False),
        ("C9002", "Billing is near the peer average.", False),
        ("C9002", "Billing is 10% above the peer average.", False),
        ("C9002", "Billing is 50% above the peer average.", True),
        ("C9002", "Check whether billing is below the peer average.", True),
        ("C9001", "Billing is not above the peer average.", True),
        ("C9015", "Billing is not above the peer average.", False),
        ("C9019", "Billing is essentially at peer level.", True),
        ("C9002", "Billing is at the peer average.", False),
    ],
)
def test_peer_comparisons_use_the_actual_signed_delta(
    report: BaselineReport, case_id: str, statement: str, grounded: bool
) -> None:
    finding = DraftFinding(text=statement, evidence_ids=[f"E:{case_id}:amount_vs_peer_avg_pct"])

    problems = _problems(report, case_id, findings=[finding])
    assert ("contradicts the signed" not in problems) == grounded


def test_model_evidence_explains_the_direction_of_a_negative_peer_delta() -> None:
    report = evaluate_batch(batch_of(row(amount_vs_peer_avg_pct="-8")))
    case = report.cases[0]
    pack = build_pack(case, (), signals=BatchSignals(report.batch))

    assert pack.model_input()["peer_amount_comparison"] == {
        "id": f"E:{case.case_id}:amount_vs_peer_avg_pct",
        "meaning": "8% below the peer average",
    }


def test_a_held_case_cannot_be_completed(report: BaselineReport) -> None:
    action = BASE.recommended_action.model_copy(update={"action_type": ActionType.COMPLETE_REVIEW})

    problems = _problems(report, "C9009", recommended_action=action)

    assert "complete_review is not allowed while a safety hold applies" in problems


def _thread(strength: ThreadStrength, *signals: str) -> list[Any]:
    thread = BASE.concern_threads[0].model_copy(
        update={
            "strength": strength,
            "signals": list(signals),
            "evidence_ids": [f"E:C9002:{signal}" for signal in signals],
        }
    )
    return [thread]


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        (
            {"concern_threads": _thread(ThreadStrength.MODERATE, "duplicate_service_billed")},
            "a High call needs a strong concern thread",
        ),
        (
            {
                "risk_level": RiskLevel.MODERATE,
                "triage_call": TriageCall.NEEDS_VERIFICATION,
                "concern_threads": _thread(ThreadStrength.WEAK, "duplicate_service_billed"),
            },
            "a Moderate call needs its strongest thread to be moderate",
        ),
        (
            # The call rests on visits, so visits must be read in a thread.
            {
                "signal_weighting": [
                    BASE.signal_weighting[0],
                    BASE.signal_weighting[1].model_copy(
                        update={"weight": SignalWeight.DRIVES_CALL}
                    ),
                ],
                "concern_threads": _thread(ThreadStrength.STRONG, "duplicate_service_billed"),
            },
            "weekly_visit_frequency must be read in a concern thread",
        ),
        (
            # A set duplicate flag can never be left out of the threads.
            {
                "signal_weighting": [
                    DraftSignalWeighting(
                        signal="weekly_visit_frequency",
                        weight=SignalWeight.DRIVES_CALL,
                        reason="Heavy weekly visits.",
                        evidence_ids=["E:C9002:weekly_visit_frequency"],
                    ),
                    BASE.signal_weighting[0].model_copy(update={"weight": SignalWeight.SUPPORTS}),
                ],
                "concern_threads": _thread(ThreadStrength.STRONG, "weekly_visit_frequency"),
            },
            "duplicate_service_billed must be read in a concern thread",
        ),
    ],
    ids=[
        "high-without-strong",
        "moderate-without-moderate",
        "driver-unthreaded",
        "flag-unthreaded",
    ],
)
def test_the_risk_level_follows_the_concern_threads(
    report: BaselineReport, changes: dict[str, Any], problem: str
) -> None:
    assert problem in _problems(report, "C9002", **changes)


def test_a_draft_may_quote_where_a_value_sits_among_same_setting_cases(
    report: BaselineReport,
) -> None:
    context = BatchSignals(report.batch).context(
        report.get("C9002").referral, ReferralField.WEEKLY_VISIT_FREQUENCY
    )
    assert context is not None
    assert context.median is not None
    median = f"{context.median:g}"
    finding = DraftFinding(
        text=f"Visits sit above the median of {median} for this care setting.",
        evidence_ids=["E:C9002:weekly_visit_frequency"],
    )

    assert _problems(report, "C9002", findings=[finding]) == ""
