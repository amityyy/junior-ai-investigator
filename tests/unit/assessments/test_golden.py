from __future__ import annotations

from investigator.assessments.golden import GoldenCase, consistency, grade, load_golden
from investigator.contracts.assessment_detail import AssessmentDraft, ThreadStrength
from investigator.contracts.assessments import RiskLevel
from investigator.rules import BaselineReport
from tests.unit.assessments.conftest import make_triage
from tests.unit.assessments.fakes import FakeKnowledge, FakeModel, draft_for, model_error

C9002 = GoldenCase(
    case_id="C9002",
    why="Synthetic test case.",
    accepted_risk=[RiskLevel.HIGH],
    drivers_any=["duplicate_service_billed"],
    legitimate_hypothesis=["correct"],
    concerning_hypothesis=["twice"],
    next_check_names=["payment"],
    prohibited=["was paid twice"],
)


def test_grades_a_draft_against_the_expected_range(report: BaselineReport) -> None:
    triage = make_triage(FakeModel(draft_for("C9002")), FakeKnowledge())
    record = triage.run(report, case_ids=["C9002"]).records[0]
    stricter = C9002.model_copy(
        update={"accepted_risk": [RiskLevel.MODERATE], "must_discount": ["weekly_visit_frequency"]}
    )

    assert grade(record, C9002).passed
    assert grade(record, stricter).misses == (
        "risk high outside moderate",
        "weekly_visit_frequency is relied on, not discounted",
    )


def test_a_rules_only_fallback_never_passes(report: BaselineReport) -> None:
    record = make_triage(FakeModel(model_error())).run(report, case_ids=["C9002"]).records[0]

    assert grade(record, C9002).misses == ("no AI draft (rules-only fallback)",)


def test_a_prohibited_reading_counts_only_when_stated(report: BaselineReport) -> None:
    golden = C9002.model_copy(update={"prohibited": ["in line with (?:the )?peers"]})

    def passes(what_would_change_my_mind: str) -> bool:
        draft = draft_for("C9002", what_would_change_my_mind=what_would_change_my_mind)
        triage = make_triage(FakeModel(draft), FakeKnowledge())
        return grade(triage.run(report, case_ids=["C9002"]).records[0], golden).passed

    assert passes("If billing were in line with peers, the concern would drop.")
    assert not passes("Billing is in line with peers.")


def test_consistency_shows_whether_repeated_runs_agree(report: BaselineReport) -> None:
    moderate = draft_for(
        "C9002",
        risk_level=RiskLevel.MODERATE,
        concern_threads=[
            draft_for("C9002")
            .concern_threads[0]
            .model_copy(update={"strength": ThreadStrength.MODERATE})
        ],
    )
    triage = make_triage(FakeModel(draft_for("C9002"), moderate), FakeKnowledge())
    records = [triage.run(report, case_ids=["C9002"]).records[0] for _ in range(2)]

    result = consistency(C9002, records)

    assert result.risks == ("high", "moderate")
    assert (result.same_risk, result.same_call, result.passed) == (False, True, 1)
    assert result.misses == ("risk moderate outside high",)


def test_the_committed_golden_cases_cover_the_design_examples() -> None:
    cases = {case.case_id: case for case in load_golden()}

    assert {"C1001", "C1022", "C1031", "C1037", "C1042", "C1050"} <= set(cases)
    # Cases whose peer comparison was misread, or rated below their identical-profile peer.
    assert {"C1006", "C1023", "C1024", "C1036"} <= set(cases)
    assert cases["C1050"].accepted_risk == [RiskLevel.MODERATE]


def test_a_signal_that_must_not_count_may_be_discounted_or_left_unweighed(
    report: BaselineReport,
) -> None:
    golden = C9002.model_copy(update={"must_discount": ["weekly_visit_frequency"]})
    supports = draft_for("C9002")
    # A High call still rests on two signals; visits is simply never weighed.
    overlap = supports.signal_weighting[1].model_copy(
        update={
            "signal": "service_overlap_other_provider",
            "evidence_ids": ["E:C9002:service_overlap_other_provider"],
        }
    )
    unweighed = draft_for("C9002", signal_weighting=[supports.signal_weighting[0], overlap])

    def misses(draft: AssessmentDraft) -> tuple[str, ...]:
        triage = make_triage(FakeModel(draft), FakeKnowledge())
        return grade(triage.run(report, case_ids=["C9002"]).records[0], golden).misses

    assert misses(supports) == ("weekly_visit_frequency is relied on, not discounted",)
    assert misses(unweighed) == ()
