"""Facts about the ten screening signals, computed in code from the referral file: how each
number spreads among referred cases of the same care setting, how often each flag is set, which
signals move together, and where one case sits. No cutoffs and no levels: the AI decides what a
position means (design plan section 3, "How the AI judges each case")."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import combinations
from statistics import median, quantiles

from investigator.contracts.common import CareSetting
from investigator.contracts.signal_guide import (
    SettingFlagRate,
    SettingSpread,
    SignalContext,
    SignalFacts,
    SignalPair,
)
from investigator.referrals.models import Referral, ReferralBatch
from investigator.referrals.schema import FIELD_SPECS, ReferralField, ValueKind
from investigator.rules.cutoffs import BILLING_INTEGRITY_FLAGS, care_setting_for

_F = ReferralField
FLAG_SIGNALS: tuple[ReferralField, ...] = (
    _F.DUPLICATE_SERVICE_BILLED,
    _F.SERVICE_OVERLAP_OTHER_PROVIDER,
    _F.SHARED_CONTACT_WITH_PROVIDER,
    _F.RECENT_POLICY_CHANGE_FLAG,
)
NUMBER_SIGNALS: tuple[ReferralField, ...] = (
    _F.WEEKLY_VISIT_FREQUENCY,
    _F.MEMBER_PROVIDER_DISTANCE_MILES,
    _F.WEEKEND_BILLING_RATIO,
    _F.AMOUNT_VS_PEER_AVG_PCT,
    _F.ROUND_DOLLAR_BILLING_RATIO,
    _F.PRIOR_CLAIMS_LAST_12MO,
)
# Billing integrity first, then the numbers, then relationship and context: the order every
# case shows them in, so cases compare side by side.
SIGNALS: tuple[ReferralField, ...] = (
    _F.DUPLICATE_SERVICE_BILLED,
    _F.SERVICE_OVERLAP_OTHER_PROVIDER,
    _F.WEEKLY_VISIT_FREQUENCY,
    _F.MEMBER_PROVIDER_DISTANCE_MILES,
    _F.WEEKEND_BILLING_RATIO,
    _F.AMOUNT_VS_PEER_AVG_PCT,
    _F.ROUND_DOLLAR_BILLING_RATIO,
    _F.SHARED_CONTACT_WITH_PROVIDER,
    _F.RECENT_POLICY_CHANGE_FLAG,
    _F.PRIOR_CLAIMS_LAST_12MO,
)
SIGNAL_NAMES = frozenset(signal.value for signal in SIGNALS)


def _round(value: float, signal: ReferralField) -> float:
    places = 2 if FIELD_SPECS[signal].kind is ValueKind.RATIO else 1
    rounded = round(value, places)
    return float(int(rounded)) if rounded == int(rounded) else rounded


def _value(referral: Referral, signal: ReferralField) -> float | None:
    if signal in FLAG_SIGNALS:
        flag = referral.flag(signal)
        return None if flag is None else float(flag)
    return referral.number(signal)


@dataclass(frozen=True, slots=True)
class BatchSignals:
    """One referral file's signal values, grouped by care setting."""

    batch: ReferralBatch

    def setting(self, referral: Referral) -> CareSetting | None:
        return care_setting_for(referral.care_type)

    def _peers(self, setting: CareSetting | None) -> list[Referral]:
        # An unknown care setting is compared with every referred case.
        return [r for r in self.batch.referrals if setting is None or self.setting(r) is setting]

    def context(self, referral: Referral, signal: ReferralField) -> SignalContext | None:
        """Where this case's value sits among same-setting cases; None if the value is unknown."""
        value = _value(referral, signal)
        if value is None:
            return None
        setting = self.setting(referral)
        values = [v for r in self._peers(setting) if (v := _value(r, signal)) is not None]
        if signal in FLAG_SIGNALS:
            return SignalContext(
                kind="flag",
                care_setting=setting,
                compared_cases=len(values),
                median=None,
                cases_lower=None,
                cases_higher=None,
                set_cases=sum(v == 1 for v in values),
            )
        low, _, high = _quartiles(sorted(values))
        return SignalContext(
            kind="number",
            care_setting=setting,
            compared_cases=len(values),
            median=_round(median(values), signal),
            lower_quartile=_round(low, signal),
            upper_quartile=_round(high, signal),
            cases_lower=sum(v < value for v in values),
            cases_higher=sum(v > value for v in values),
            set_cases=None,
        )

    def facts(self) -> SignalFacts:
        referrals = self.batch.referrals
        spreads = [
            _spread(setting, signal, self._peers(setting))
            for setting in CareSetting
            for signal in NUMBER_SIGNALS
        ]
        rates = [
            SettingFlagRate(
                care_setting=setting,
                signal=signal.value,
                set_count=sum(r.flag(signal) is True for r in self._peers(setting)),
                case_count=sum(r.flag(signal) is not None for r in self._peers(setting)),
            )
            for setting in CareSetting
            for signal in FLAG_SIGNALS
        ]
        flags = [[r.flag(signal) is True for signal in FLAG_SIGNALS] for r in referrals]
        return SignalFacts(
            case_count=len(referrals),
            spreads=spreads,
            flag_rates=rates,
            pairs=_pairs(referrals),
            both_integrity_flags=sum(
                all(r.flag(name) is True for name in BILLING_INTEGRITY_FLAGS) for r in referrals
            ),
            all_four_flags=sum(all(row) for row in flags),
            no_flags=sum(not any(row) for row in flags),
        )


def _spread(
    setting: CareSetting, signal: ReferralField, peers: Sequence[Referral]
) -> SettingSpread:
    values = sorted(v for r in peers if (v := r.number(signal)) is not None)
    if not values:
        return SettingSpread(
            care_setting=setting,
            signal=signal.value,
            case_count=0,
            minimum=None,
            lower_quartile=None,
            median=None,
            upper_quartile=None,
            maximum=None,
        )
    low, mid, high = _quartiles(values)
    return SettingSpread(
        care_setting=setting,
        signal=signal.value,
        case_count=len(values),
        minimum=_round(values[0], signal),
        lower_quartile=_round(low, signal),
        median=_round(mid, signal),
        upper_quartile=_round(high, signal),
        maximum=_round(values[-1], signal),
    )


def _quartiles(values: Sequence[float]) -> tuple[float, float, float]:
    if len(values) == 1:
        return values[0], values[0], values[0]
    low, mid, high = quantiles(values, n=4, method="inclusive")
    return low, mid, high


def _pairs(referrals: Iterable[Referral]) -> list[SignalPair]:
    rows = list(referrals)
    pairs = []
    for first, second in combinations(SIGNALS, 2):
        both = [
            (a, b)
            for r in rows
            if (a := _value(r, first)) is not None and (b := _value(r, second)) is not None
        ]
        correlation = _pearson(both)
        if correlation is not None:
            pairs.append(
                SignalPair(first=first.value, second=second.value, correlation=correlation)
            )
    return pairs


def _pearson(points: Sequence[tuple[float, float]]) -> float | None:
    if len(points) < 3:
        return None
    xs, ys = zip(*points, strict=True)
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return None
    correlation: float = round(sum((x - mx) * (y - my) for x, y in points) / (sx * sy), 2)
    return correlation
