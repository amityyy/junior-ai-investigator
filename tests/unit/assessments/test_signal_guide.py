from __future__ import annotations

import json
from pathlib import Path

import pytest

from investigator.assessments.counterfactual import (
    Counterfactual,
    load_counterfactuals,
    run_counterfactuals,
)
from investigator.assessments.guide_writer import write_signal_guide
from investigator.assessments.prompt import DraftRequest
from investigator.assessments.retrieval import notable_signals
from investigator.assessments.signal_context import BatchSignals
from investigator.assessments.signal_guide import check_guide
from investigator.contracts.assessment_detail import AssessmentDraft, DraftFinding, ThreadStrength
from investigator.contracts.assessments import RiskLevel, TriageCall
from investigator.contracts.signal_guide import SignalRole
from investigator.referrals import ReferralField, load_referral_csv
from investigator.rules import evaluate_batch
from tests.builders import batch_of, csv_bytes, row
from tests.unit.assessments.conftest import make_triage
from tests.unit.assessments.fakes import FakeKnowledge, FakeModel, draft_for, guide_draft

_F = ReferralField


def test_positions_compare_a_value_only_with_cases_of_the_same_care_setting() -> None:
    batch = batch_of(
        row(case_id="C9601", weekly_visit_frequency="3"),
        row(case_id="C9602", weekly_visit_frequency="5"),
        row(case_id="C9603", weekly_visit_frequency="9", duplicate_service_billed="1"),
        # An in-home case with far more visits never enters the adult day comparison.
        row(case_id="C9604", care_type="Home Health Aide", weekly_visit_frequency="20"),
    )
    signals = BatchSignals(batch)

    visits = signals.context(batch.get("C9603"), _F.WEEKLY_VISIT_FREQUENCY)
    flag = signals.context(batch.get("C9601"), _F.DUPLICATE_SERVICE_BILLED)

    assert visits is not None
    assert flag is not None
    assert (visits.compared_cases, visits.median, visits.cases_lower, visits.cases_higher) == (
        3,
        5,
        2,
        0,
    )
    assert (flag.kind, flag.compared_cases, flag.set_cases) == ("flag", 3, 1)
    facts = signals.facts()
    assert facts.both_integrity_flags == 0
    assert facts.no_flags == 3


def test_a_missing_value_has_no_position_and_is_not_counted() -> None:
    batch = batch_of(
        row(case_id="C9601", weekly_visit_frequency=""),
        row(case_id="C9602", weekly_visit_frequency="4"),
    )
    signals = BatchSignals(batch)

    assert signals.context(batch.get("C9601"), _F.WEEKLY_VISIT_FREQUENCY) is None
    other = signals.context(batch.get("C9602"), _F.WEEKLY_VISIT_FREQUENCY)
    assert other is not None
    assert other.compared_cases == 1


def test_guidance_is_looked_up_for_set_flags_and_the_highest_values_in_the_setting() -> None:
    rows = [row(case_id=f"C96{n:02d}", weekly_visit_frequency=str(n)) for n in range(1, 9)]
    rows.append(row(case_id="C9699", weekly_visit_frequency="30", duplicate_service_billed="1"))
    report = evaluate_batch(batch_of(*rows))
    signals = BatchSignals(report.batch)

    assert notable_signals(report.get("C9699"), signals)[:2] == [
        _F.DUPLICATE_SERVICE_BILLED,
        _F.WEEKLY_VISIT_FREQUENCY,
    ]
    assert notable_signals(report.get("C9601"), signals) == []


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"signals": guide_draft().signals[1:]}, "signals is missing duplicate_service_billed"),
        (
            {"overview": "FIXTURE: visits above 37 a week are concerning."},
            "overview uses numbers not in the facts: 37",
        ),
        (
            {"overview": "FIXTURE: weigh weekend_billing_ratio with care."},
            "overview uses the field name weekend_billing_ratio",
        ),
        (
            {
                "signals": [
                    s.model_copy(update={"role": SignalRole.SUPPORTING})
                    for s in guide_draft().signals
                ]
            },
            "at least one signal must be primary",
        ),
    ],
    ids=["missing-signal", "invented-cutoff", "field-name", "no-primary"],
)
def test_the_signal_guide_is_checked_before_any_case_reads_it(
    changes: dict[str, object], problem: str
) -> None:
    facts = BatchSignals(batch_of(row(case_id="C9601"), row(case_id="C9602"))).facts()

    assert problem in "; ".join(check_guide(guide_draft(**changes), facts))
    assert check_guide(guide_draft(), facts) == []


def test_a_counterfactual_changes_only_its_case_and_checks_the_direction(tmp_path: Path) -> None:
    csv_path = tmp_path / "referrals.csv"
    csv_path.write_bytes(
        csv_bytes([row(case_id="C9601"), row(case_id="C9602", weekly_visit_frequency="4")])
    )
    seen: list[str] = []

    def scripted(request: DraftRequest) -> AssessmentDraft:
        evidence = json.loads(request.case_evidence)["evidence"]
        flag = next(e for e in evidence if e["field"] == "duplicate_service_billed")["value"]
        seen.append(f"{request.case_id}:{'set' if flag else 'off'}")
        if not flag:
            return _low(request.case_id)
        # The scripted finding quotes 10 visits, which this builder row does not have.
        finding = DraftFinding(
            text="The duplicate flag warrants reconciling the billed lines.",
            evidence_ids=[f"E:{request.case_id}:duplicate_service_billed"],
        )
        return draft_for(request.case_id, findings=[finding])

    item = Counterfactual(
        id="c9601-duplicate-set",
        case_id="C9601",
        changes={"duplicate_service_billed": "1"},
        why="A set duplicate flag should raise a quiet case.",
        expect="higher",
    )
    triage = make_triage(FakeModel(scripted), FakeKnowledge())
    guide = write_signal_guide(FakeModel(), BatchSignals(load_referral_csv(csv_path)).facts())

    [result] = run_counterfactuals(triage, csv_path, [item], guide)

    assert (result.base.summary.risk_level, result.variant.summary.risk_level) == (
        RiskLevel.LOW,
        RiskLevel.HIGH,
    )
    assert result.passed
    assert seen == ["C9601:off", "C9601:set"]


def test_the_committed_counterfactuals_name_supplied_cases() -> None:
    items = load_counterfactuals()

    assert {item.case_id for item in items} >= {"C1006", "C1022", "C1024", "C1042", "C1050"}


def _low(case_id: str) -> AssessmentDraft:
    """A Low draft for a quiet builder row: visits read in one weak thread."""
    base = draft_for(case_id)
    weak = base.concern_threads[0].model_copy(
        update={
            "strength": ThreadStrength.WEAK,
            "signals": ["weekly_visit_frequency"],
            "evidence_ids": [f"E:{case_id}:weekly_visit_frequency"],
        }
    )
    return base.model_copy(
        update={
            "risk_level": RiskLevel.LOW,
            "triage_call": TriageCall.LIKELY_FALSE_POSITIVE,
            "signal_weighting": [
                w for w in base.signal_weighting if w.signal == "weekly_visit_frequency"
            ],
            "concern_threads": [weak],
        }
    )
