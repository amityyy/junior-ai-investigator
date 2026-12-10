from __future__ import annotations

from pathlib import Path

import pytest

from investigator.contracts.assessments import RiskLevel
from investigator.contracts.cases import HoldCode, Lane
from investigator.referrals import ReferralField, load_referral_csv
from investigator.rules import evaluate_batch

pytestmark = pytest.mark.supplied_data

C1001_AND_C1031 = ("C1001", "C1031")
ALL_FOUR_FLAGS = (
    "duplicate_service_billed",
    "shared_contact_with_provider",
    "recent_policy_change_flag",
    "service_overlap_other_provider",
)


def test_the_supplied_file_matches_the_design_plan(supplied_referrals_csv: Path) -> None:
    batch = load_referral_csv(supplied_referrals_csv)
    report = evaluate_batch(batch)

    assert len(batch.referrals) == 50
    assert batch.claim_number_count == 49
    assert batch.issues == ()
    assert dict(report.risk_counts) == {
        RiskLevel.HIGH: 8,
        RiskLevel.MODERATE: 12,
        RiskLevel.LOW: 30,
        RiskLevel.UNCERTAIN: 0,
    }
    assert dict(report.lane_counts) == {
        Lane.PRIORITY_REVIEW: 8,
        Lane.VERIFY_NEXT: 13,
        Lane.QUICK_REVIEW: 29,
    }
    assert dict(report.lane_amount_cents) == {
        Lane.PRIORITY_REVIEW: 31_990_900,
        Lane.VERIFY_NEXT: 16_049_700,
        Lane.QUICK_REVIEW: 8_906_600,
    }


def test_the_repeated_claim_number_keeps_both_cases_and_blocks_closure(
    supplied_referrals_csv: Path,
) -> None:
    report = evaluate_batch(load_referral_csv(supplied_referrals_csv))

    assert report.batch.shared_claim_numbers == {"LTC-2034786": C1001_AND_C1031}
    first, second = (report.get(case_id) for case_id in C1001_AND_C1031)
    assert first.referral is not second.referral
    for case, other in ((first, "C1031"), (second, "C1001")):
        assert [hold.code for hold in case.holds] == [HoldCode.SHARED_CLAIM_NUMBER]
        assert case.holds[0].related_case_ids == [other]
        assert not case.closure.allowed
        assert case.lane is not Lane.QUICK_REVIEW
    assert [case.case_id for case in report.held_cases] == list(C1001_AND_C1031)


def test_the_high_cases_are_the_rows_with_every_flag_set(supplied_referrals_csv: Path) -> None:
    report = evaluate_batch(load_referral_csv(supplied_referrals_csv))

    high = {case.case_id for case in report.cases if case.risk is RiskLevel.HIGH}
    all_flags = {
        case.case_id
        for case in report.cases
        if all(case.referral.flag(ReferralField(name)) for name in ALL_FOUR_FLAGS)
    }
    assert len(high) == 8
    assert high == all_flags
