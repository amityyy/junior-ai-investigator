"""The one labeled table of screening cutoffs (design plan section 2). These are prototype
cutoffs, not industry standards; do not tune them to fill lanes."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from investigator.referrals.schema import ReferralField


class CareSetting(StrEnum):
    ADULT_DAY = "adult_day"
    IN_HOME = "in_home"
    RESIDENTIAL = "residential"


CARE_SETTINGS: Mapping[str, CareSetting] = MappingProxyType(
    {
        "Adult Day Care": CareSetting.ADULT_DAY,
        "Home Health Aide": CareSetting.IN_HOME,
        "In-Home Care": CareSetting.IN_HOME,
        "Assisted Living": CareSetting.RESIDENTIAL,
        "Skilled Nursing": CareSetting.RESIDENTIAL,
    }
)


@dataclass(frozen=True, slots=True)
class Cutoff:
    """A value equal to a cutoff meets it."""

    watch: float
    elevated: float

    def __post_init__(self) -> None:
        if self.watch > self.elevated:
            raise ValueError("the watch cutoff cannot be above the elevated cutoff")


_F = ReferralField
_S = CareSetting


def _same(cutoff: Cutoff) -> Mapping[CareSetting, Cutoff | None]:
    return MappingProxyType(dict.fromkeys(CareSetting, cutoff))


# None means context only: shown to the investigator but never scored.
CUTOFFS: Mapping[ReferralField, Mapping[CareSetting, Cutoff | None]] = MappingProxyType(
    {
        _F.WEEKLY_VISIT_FREQUENCY: MappingProxyType(
            {_S.ADULT_DAY: Cutoff(6, 7), _S.IN_HOME: Cutoff(8, 10), _S.RESIDENTIAL: Cutoff(8, 10)}
        ),
        _F.MEMBER_PROVIDER_DISTANCE_MILES: MappingProxyType(
            {_S.ADULT_DAY: Cutoff(25, 50), _S.IN_HOME: Cutoff(30, 60), _S.RESIDENTIAL: None}
        ),
        _F.WEEKEND_BILLING_RATIO: MappingProxyType(
            {
                _S.ADULT_DAY: Cutoff(0.15, 0.25),
                _S.IN_HOME: Cutoff(0.30, 0.40),
                _S.RESIDENTIAL: Cutoff(0.40, 0.50),
            }
        ),
        _F.AMOUNT_VS_PEER_AVG_PCT: _same(Cutoff(25, 50)),
        _F.ROUND_DOLLAR_BILLING_RATIO: _same(Cutoff(0.30, 0.50)),
    }
)

SCORED_SIGNALS: tuple[ReferralField, ...] = tuple(CUTOFFS)
BILLING_PATTERN_SIGNALS = (
    _F.WEEKEND_BILLING_RATIO,
    _F.AMOUNT_VS_PEER_AVG_PCT,
    _F.ROUND_DOLLAR_BILLING_RATIO,
)
BILLING_INTEGRITY_FLAGS = (_F.DUPLICATE_SERVICE_BILLED, _F.SERVICE_OVERLAP_OTHER_PROVIDER)
SHARED_CONTACT_FLAG = _F.SHARED_CONTACT_WITH_PROVIDER


def care_setting_for(care_type: str | None) -> CareSetting | None:
    return CARE_SETTINGS.get(care_type) if care_type is not None else None


def cutoff_for(signal: ReferralField, setting: CareSetting) -> Cutoff | None:
    return CUTOFFS[signal][setting]
