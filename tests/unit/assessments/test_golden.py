from __future__ import annotations

from investigator.assessments.golden import GoldenCase, grade, load_golden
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
        "weekly_visit_frequency is not discounted",
    )


def test_a_rules_only_fallback_never_passes(report: BaselineReport) -> None:
    record = make_triage(FakeModel(model_error())).run(report, case_ids=["C9002"]).records[0]

    assert grade(record, C9002).misses == ("no AI draft (rules-only fallback)",)


def test_the_committed_golden_cases_cover_the_design_examples() -> None:
    cases = {case.case_id: case for case in load_golden()}

    assert {"C1001", "C1022", "C1031", "C1037", "C1042", "C1050"} <= set(cases)
    assert cases["C1050"].accepted_risk == [RiskLevel.MODERATE]
