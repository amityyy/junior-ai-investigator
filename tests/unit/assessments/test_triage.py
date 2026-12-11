from __future__ import annotations

import json

import pytest

from investigator.assessments.build import disagreement_hold
from investigator.assessments.model import FallbackReason, ModelCallError
from investigator.contracts.assessment_detail import DraftSignalWeighting, SignalWeight, SourceLabel
from investigator.contracts.assessments import AssessmentKind, RiskLevel, TriageCall
from investigator.contracts.cases import HoldCode, Lane
from investigator.rules import BaselineReport, lane_for
from tests.support import EventLog
from tests.unit.assessments.conftest import make_triage
from tests.unit.assessments.fakes import PASSAGE, FakeKnowledge, FakeModel, draft_for, model_error

INVALID = draft_for("C9002", takeaway="Fraud occurred on this claim.")


def test_retrieves_guidance_first_and_keeps_it_separate_from_case_evidence(
    report: BaselineReport,
) -> None:
    events: list[str] = []
    model = FakeModel(draft_for("C9002"))
    model.events = events
    knowledge = FakeKnowledge(events)

    make_triage(model, knowledge).run(report, case_ids=["C9002"])

    assert events == ["search", "model"]
    request = model.requests[0]
    # Batch triage reads flags the same way reassessment and chat do.
    assert "count them as one billing-integrity" in request.instructions
    assert "This applies to those two flags only." in request.instructions
    evidence = json.loads(request.case_evidence)
    assert PASSAGE.citation_id in request.public_guidance
    assert PASSAGE.citation_id not in request.case_evidence
    # The model never sees the rule baseline's risk band or its reasons.
    assert not any("risk" in key or "baseline" in key for key in evidence)
    assert "Billing integrity flag" not in request.case_evidence
    # Only generic words go to the search service: no case ID, claim number or value.
    assert all(
        "C9002" not in query and "9002" not in query for query in knowledge.requests[0].queries
    )


def test_a_valid_draft_is_saved_with_app_attached_labels_and_lane(
    report: BaselineReport, log_events: EventLog
) -> None:
    batch = make_triage(FakeModel(draft_for("C9002")), FakeKnowledge()).run(
        report, case_ids=["C9002"]
    )

    record = batch.records[0]
    assert record.summary.ref.kind is AssessmentKind.AI_DRAFT
    assert record.summary.ref.assessment_id.startswith("asm_C9002_v1_")
    assert record.lane is Lane.PRIORITY_REVIEW
    assert record.rule_comparison.agrees
    # A validated K citation makes the step source-backed; findings rest on case data.
    assert record.steps[0].label is SourceLabel.SOURCE_BACKED
    assert record.findings[0].label is SourceLabel.FROM_THE_DATA
    assert (batch.info.ai_draft_count, batch.info.rules_only_fallback_count) == (1, 0)
    assert batch.info.model == "fake-model-for-tests"
    logged = log_events.one("assessment.case_completed")
    assert logged["assessment_id"] == record.summary.ref.assessment_id
    assert (logged["kind"], logged["risk_level"], logged["rule_baseline_risk"]) == (
        "ai_draft",
        "high",
        "high",
    )
    assert (logged["agrees_with_rules"], logged["attempts"], logged["guidance_passages"]) == (
        True,
        1,
        1,
    )
    assert log_events.one("assessment.batch_completed")["ai_draft_count"] == 1


def test_ai_low_against_rules_high_adds_a_disagreement_hold(report: BaselineReport) -> None:
    # A Low call must discount every elevated signal and integrity flag explicitly.
    discounted = [
        DraftSignalWeighting(
            signal=name,
            weight=SignalWeight.DISCOUNTED,
            reason="Weak on its own for this care setting.",
            evidence_ids=[f"E:C9002:{name}"],
        )
        for name in (
            "duplicate_service_billed",
            "weekly_visit_frequency",
            "weekend_billing_ratio",
            "amount_vs_peer_avg_pct",
        )
    ]
    low = draft_for(
        "C9002",
        risk_level=RiskLevel.LOW,
        triage_call=TriageCall.LIKELY_FALSE_POSITIVE,
        signal_weighting=discounted,
    )

    record = make_triage(FakeModel(low), FakeKnowledge()).run(report, case_ids=["C9002"]).records[0]

    assert record.summary.risk_level is RiskLevel.LOW
    assert [hold.code for hold in record.holds] == [HoldCode.AI_RULES_DISAGREEMENT]
    assert record.lane is Lane.VERIFY_NEXT
    assert not record.rule_comparison.agrees


@pytest.mark.parametrize(
    ("case_id", "assessed", "held"),
    [
        # Rules Moderate on Watch-level signals only, with no integrity flag: still held.
        ("C9004", RiskLevel.LOW, True),
        ("C9004", RiskLevel.MODERATE, False),
        ("C9001", RiskLevel.LOW, False),
        # Rating a case higher than the rules is always allowed.
        ("C9001", RiskLevel.MODERATE, False),
    ],
)
def test_a_low_call_below_the_rules_keeps_the_case_out_of_quick_review(
    report: BaselineReport, case_id: str, assessed: RiskLevel, held: bool
) -> None:
    case = next(item for item in report.cases if item.referral.case_id == case_id)

    hold = disagreement_hold(case, assessed)

    assert (hold is not None) is held
    if hold:
        assert "the rules rated it Moderate" in hold.message
        assert lane_for(assessed, [hold]) is Lane.VERIFY_NEXT


def test_an_invalid_draft_is_retried_once_with_the_failed_checks(report: BaselineReport) -> None:
    model = FakeModel(INVALID, draft_for("C9002"))

    record = make_triage(model, FakeKnowledge()).run(report, case_ids=["C9002"]).records[0]

    assert len(model.requests) == 2
    assert record.summary.ref.kind is AssessmentKind.AI_DRAFT
    # Same prompt both times; only the retry carries what the code checks rejected.
    first, retry = model.requests
    assert first.feedback == ()
    assert retry.feedback == ("takeaway states a conclusion the AI may not draw",)
    assert (retry.instructions, retry.case_evidence) == (first.instructions, first.case_evidence)


def test_falls_back_to_the_labeled_rules_template_and_counts_it_separately(
    report: BaselineReport, log_events: EventLog
) -> None:
    timeout = ModelCallError(FallbackReason.MODEL_TIMEOUT, retryable=True)
    model = FakeModel(INVALID, INVALID, timeout, timeout)

    batch = make_triage(model).run(report, case_ids=["C9002", "C9003"], concurrency=1)

    first, second = batch.records
    assert first.summary.fallback_reason == "invalid_model_output"
    assert second.summary.fallback_reason == "model_timeout"
    assert first.summary.ref.kind is AssessmentKind.RULES_ONLY_FALLBACK
    assert first.draft is None
    assert first.summary.risk_level is report.get("C9002").risk
    assert first.summary.takeaway.startswith("Rules-only fallback (AI draft unavailable).")
    assert (batch.info.ai_draft_count, batch.info.rules_only_fallback_count) == (0, 2)
    assert batch.info.model is None
    assert len(model.requests) == 4
    failures = log_events.events("assessment.attempt_failed")
    assert [(f["case_id"], f["attempt"], f["reason"]) for f in failures] == [
        ("C9002", 1, "invalid_model_output"),
        ("C9002", 2, "invalid_model_output"),
        ("C9003", 1, "model_timeout"),
        ("C9003", 2, "model_timeout"),
    ]
    # Validation problems name the check that failed, not the model's words.
    assert "Fraud occurred" not in json.dumps(failures)
    assert failures[0]["problems"]
    completed = log_events.events("assessment.case_completed")
    assert [(c["kind"], c["fallback_reason"], c["attempts"]) for c in completed] == [
        ("rules_only_fallback", "invalid_model_output", 2),
        ("rules_only_fallback", "model_timeout", 2),
    ]
    assert log_events.one("assessment.batch_completed")["rules_only_fallback_count"] == 2


def test_a_non_retryable_error_falls_back_after_one_call(report: BaselineReport) -> None:
    model = FakeModel(model_error())

    record = make_triage(model).run(report, case_ids=["C9002"]).records[0]

    assert len(model.requests) == 1
    assert record.summary.fallback_reason == "model_error"
    assert record.guidance.reason_code == "not_connected"


def test_a_held_case_starts_with_the_check_the_hold_requires(report: BaselineReport) -> None:
    record = make_triage(FakeModel(model_error())).run(report, case_ids=["C9009"]).records[0]

    first = record.steps[0]
    assert first.required_by_hold
    assert "CLM-SHARED-1" in first.text
    assert record.summary.first_step == first.text
    assert record.lane is not Lane.QUICK_REVIEW
