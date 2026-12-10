from __future__ import annotations

import pytest

from investigator.contracts.assessments import RiskLevel
from investigator.contracts.cases import HoldCode, Lane
from investigator.referrals import ReferralField, load_referral_csv
from investigator.rules import (
    LOW_REASON,
    BaselineReport,
    evaluate_baseline,
    evaluate_batch,
    required_inputs,
)
from investigator.rules.cutoffs import CareSetting
from tests.builders import batch_of, row
from tests.support import EDGE_CASES_CSV

_F = ReferralField
_R = RiskLevel
_L = Lane

# Expected outcome for every row of tests/fixtures/referrals/edge_cases.csv.
EXPECTED = {
    "C9001": (_R.LOW, _L.QUICK_REVIEW),  # quiet case
    "C9002": (_R.HIGH, _L.PRIORITY_REVIEW),  # every High condition exactly at its cutoff
    "C9003": (_R.MODERATE, _L.VERIFY_NEXT),  # peer 49.9: one elevated billing signal short
    "C9004": (_R.MODERATE, _L.VERIFY_NEXT),  # two different signals exactly at Watch
    "C9005": (_R.LOW, _L.QUICK_REVIEW),  # a single Watch signal
    "C9006": (_R.LOW, _L.QUICK_REVIEW),  # residential distance 500 is context only
    "C9007": (_R.MODERATE, _L.VERIFY_NEXT),  # in-home distance exactly 60 is elevated
    "C9008": (_R.MODERATE, _L.VERIFY_NEXT),  # shared contact alone
    "C9009": (_R.LOW, _L.VERIFY_NEXT),  # repeated claim number keeps it out of Quick review
    "C9010": (_R.HIGH, _L.PRIORITY_REVIEW),  # repeated claim number does not lower Priority
    "C9011": (_R.UNCERTAIN, _L.VERIFY_NEXT),  # blank visit frequency
    "C9012": (_R.UNCERTAIN, _L.VERIFY_NEXT),  # flag of 2
    "C9013": (_R.UNCERTAIN, _L.VERIFY_NEXT),  # ratio above 1
    "C9014": (_R.UNCERTAIN, _L.VERIFY_NEXT),  # unknown care type
    "C9015": (_R.UNCERTAIN, _L.VERIFY_NEXT),  # peer percentage of -100
    "C9016": (_R.LOW, _L.QUICK_REVIEW),  # bad date, amount and state are not rule inputs
    "C9017": (_R.LOW, _L.QUICK_REVIEW),  # policy change and prior claims are context only
    "C9018": (_R.LOW, _L.QUICK_REVIEW),  # residential distance is not needed
    "C9019": (_R.MODERATE, _L.VERIFY_NEXT),  # distance cannot stand in for a billing signal
}


@pytest.fixture(scope="module")
def edge_report() -> BaselineReport:
    return evaluate_batch(load_referral_csv(EDGE_CASES_CSV))


def test_the_fixture_lists_an_outcome_for_every_case(edge_report: BaselineReport) -> None:
    assert {case.case_id for case in edge_report.cases} == set(EXPECTED)


@pytest.mark.parametrize("case_id", sorted(EXPECTED))
def test_risk_band_and_lane(edge_report: BaselineReport, case_id: str) -> None:
    case = edge_report.get(case_id)

    assert (case.risk, case.lane) == EXPECTED[case_id], case.baseline.reasons


def test_uncertain_names_the_value_to_check_and_never_reads_it_as_zero() -> None:
    referral = batch_of(row(weekly_visit_frequency="")).referrals[0]
    baseline = evaluate_baseline(referral)

    assert baseline.risk is RiskLevel.UNCERTAIN
    assert baseline.unknown_inputs == (_F.WEEKLY_VISIT_FREQUENCY,)
    assert baseline.marker(_F.WEEKLY_VISIT_FREQUENCY).value is None
    assert "Weekly visit frequency (missing)" in baseline.reasons[0]
    assert baseline.citation_ids == ("E:C9500:weekly_visit_frequency",)


def test_uncertain_comes_before_high() -> None:
    referral = batch_of(
        row(
            duplicate_service_billed="1",
            weekly_visit_frequency="9",
            weekend_billing_ratio="0.9",
            amount_vs_peer_avg_pct="90",
            round_dollar_billing_ratio="",
        )
    ).referrals[0]

    assert evaluate_baseline(referral).risk is RiskLevel.UNCERTAIN


def test_high_reasons_cite_the_signals_that_met_the_rule() -> None:
    referral = load_referral_csv(EDGE_CASES_CSV).get("C9002")
    baseline = evaluate_baseline(referral)

    assert baseline.integrity_flags == (_F.DUPLICATE_SERVICE_BILLED,)
    assert baseline.citation_ids == (
        "E:C9002:duplicate_service_billed",
        "E:C9002:weekly_visit_frequency",
        "E:C9002:weekend_billing_ratio",
        "E:C9002:amount_vs_peer_avg_pct",
    )
    assert "Elevated visit frequency: Weekly visit frequency (10)" in baseline.reasons[1]


def test_low_does_not_claim_there_is_no_fraud() -> None:
    baseline = evaluate_baseline(batch_of(row()).referrals[0])

    assert baseline.reasons == (LOW_REASON,)
    assert "fraud" not in LOW_REASON.lower()


def test_residential_cases_do_not_need_a_distance() -> None:
    assert _F.MEMBER_PROVIDER_DISTANCE_MILES not in required_inputs(CareSetting.RESIDENTIAL)
    assert _F.MEMBER_PROVIDER_DISTANCE_MILES in required_inputs(CareSetting.IN_HOME)
    assert _F.STATE not in required_inputs(None)
    assert _F.CLAIM_AMOUNT_USD not in required_inputs(None)


@pytest.mark.parametrize(
    "context",
    [
        {"state": "AK"},
        {"state": ""},
        {"claim_amount_usd": "0.01"},
        {"claim_amount_usd": "999999.99"},
        {"claim_amount_usd": ""},
        {"prior_claims_last_12mo": "40"},
        {"recent_policy_change_flag": "1"},
        {"claim_date": "not a date"},
    ],
)
def test_state_amount_and_context_never_change_risk(context: dict[str, str]) -> None:
    for referral in load_referral_csv(EDGE_CASES_CSV).referrals:
        original = {
            field.value: field_value.raw or "" for field, field_value in referral.fields.items()
        }
        changed = batch_of({**original, **context}).referrals[0]

        assert evaluate_baseline(changed).risk is evaluate_baseline(referral).risk, referral.case_id


def test_missing_required_input_holds_but_bad_context_does_not() -> None:
    report = evaluate_batch(load_referral_csv(EDGE_CASES_CSV))

    assert [hold.code for hold in report.get("C9011").holds] == [HoldCode.MISSING_REQUIRED_INPUT]
    assert report.get("C9016").holds == ()
