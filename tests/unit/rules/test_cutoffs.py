from __future__ import annotations

import pytest

from investigator.referrals import CARE_TYPES, ReferralField
from investigator.rules import (
    CARE_SETTINGS,
    SCORED_SIGNALS,
    CareSetting,
    Cutoff,
    SignalLevel,
    evaluate_baseline,
)
from tests.builders import batch_of, row

_F = ReferralField


def test_every_known_care_type_maps_to_a_care_setting() -> None:
    assert set(CARE_SETTINGS) == set(CARE_TYPES)


def test_the_watch_cutoff_cannot_exceed_the_elevated_cutoff() -> None:
    with pytest.raises(ValueError, match="watch"):
        Cutoff(watch=10, elevated=5)


# (care type, signal, watch, elevated) from the cutoff table in design plan section 2.
CUTOFF_TABLE = [
    ("Adult Day Care", _F.WEEKLY_VISIT_FREQUENCY, "6", "7"),
    ("Home Health Aide", _F.WEEKLY_VISIT_FREQUENCY, "8", "10"),
    ("Assisted Living", _F.WEEKLY_VISIT_FREQUENCY, "8", "10"),
    ("Adult Day Care", _F.MEMBER_PROVIDER_DISTANCE_MILES, "25", "50"),
    ("In-Home Care", _F.MEMBER_PROVIDER_DISTANCE_MILES, "30", "60"),
    ("Adult Day Care", _F.WEEKEND_BILLING_RATIO, "0.15", "0.25"),
    ("Home Health Aide", _F.WEEKEND_BILLING_RATIO, "0.30", "0.40"),
    ("Skilled Nursing", _F.WEEKEND_BILLING_RATIO, "0.40", "0.50"),
    ("Assisted Living", _F.AMOUNT_VS_PEER_AVG_PCT, "25", "50"),
    ("In-Home Care", _F.ROUND_DOLLAR_BILLING_RATIO, "0.30", "0.50"),
]


@pytest.mark.parametrize(("care_type", "signal", "watch", "elevated"), CUTOFF_TABLE)
def test_a_value_equal_to_a_cutoff_meets_it(
    care_type: str, signal: ReferralField, watch: str, elevated: str
) -> None:
    def level(value: str) -> SignalLevel:
        referral = batch_of(row(care_type=care_type, **{signal.value: value})).referrals[0]
        return evaluate_baseline(referral).marker(signal).level

    below_watch = f"{float(watch) - 0.01:.2f}"
    below_elevated = f"{float(elevated) - 0.01:.2f}"
    if signal is _F.WEEKLY_VISIT_FREQUENCY:
        below_watch, below_elevated = str(int(watch) - 1), str(int(elevated) - 1)

    assert level(below_watch) is SignalLevel.NORMAL
    assert level(watch) is SignalLevel.WATCH
    assert level(below_elevated) is SignalLevel.WATCH
    assert level(elevated) is SignalLevel.ELEVATED


def test_residential_distance_is_context_only() -> None:
    for care_type in ("Assisted Living", "Skilled Nursing"):
        referral = batch_of(
            row(care_type=care_type, member_provider_distance_miles="900")
        ).referrals[0]
        baseline = evaluate_baseline(referral)

        assert baseline.care_setting is CareSetting.RESIDENTIAL
        assert baseline.marker(_F.MEMBER_PROVIDER_DISTANCE_MILES).level is SignalLevel.CONTEXT_ONLY


def test_markers_cover_every_scored_signal_with_its_citation() -> None:
    baseline = evaluate_baseline(batch_of(row(case_id="C9800")).referrals[0])

    assert [marker.field for marker in baseline.markers] == list(SCORED_SIGNALS)
    assert baseline.marker(_F.WEEKEND_BILLING_RATIO).citation_id == (
        "E:C9800:weekend_billing_ratio"
    )
