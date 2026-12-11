from __future__ import annotations

from investigator.contracts.cases import ChecklistLevel
from investigator.referrals import Referral, describe_value, load_referral_csv
from investigator.referrals.schema import ReferralField
from investigator.rules import case_signals
from tests.builders import batch_of, row
from tests.support import EDGE_CASES_CSV

BATCH = load_referral_csv(EDGE_CASES_CSV)


def _levels(case_id: str) -> dict[str, tuple[ChecklistLevel, float | None]]:
    return {
        signal.field: (signal.level, signal.watch_at) for signal in case_signals(BATCH.get(case_id))
    }


def test_every_case_lists_the_same_signals_in_the_same_order() -> None:
    orders = {tuple(s.field for s in case_signals(referral)) for referral in BATCH.referrals}

    assert len(orders) == 1


def test_flags_count_like_elevated_numbers_and_cutoffs_follow_the_care_setting() -> None:
    levels = _levels("C9002")  # in-home: duplicate flag, visits and peer billing at Elevated

    assert levels["duplicate_service_billed"] == (ChecklistLevel.ELEVATED, None)
    assert levels["service_overlap_other_provider"] == (ChecklistLevel.NORMAL, None)
    assert levels["weekly_visit_frequency"] == (ChecklistLevel.ELEVATED, 8)
    assert levels["amount_vs_peer_avg_pct"] == (ChecklistLevel.ELEVATED, 25)
    assert levels["prior_claims_last_12mo"][0] is ChecklistLevel.CONTEXT_ONLY


def test_residential_distance_is_context_only_and_a_bad_value_is_never_normal() -> None:
    assert _levels("C9006")["member_provider_distance_miles"] == (ChecklistLevel.CONTEXT_ONLY, None)
    assert _levels("C9011")["weekly_visit_frequency"][0] is ChecklistLevel.UNKNOWN  # blank
    assert _levels("C9012")["duplicate_service_billed"][0] is ChecklistLevel.UNKNOWN  # flag of 2


def test_peer_billing_reads_as_a_signed_difference() -> None:
    below = batch_of(row(case_id="C9901", amount_vs_peer_avg_pct="-8")).get("C9901")

    def peer(referral: Referral) -> str:
        return describe_value(referral.field(ReferralField.AMOUNT_VS_PEER_AVG_PCT))

    assert [peer(BATCH.get(case_id)) for case_id in ("C9002", "C9001", "C9015")] == [
        "50% above",
        "0% (equal)",
        "invalid (-100)",
    ]
    assert peer(below) == "8% below"
