"""The independent rule baseline: a predictable second opinion, not the final priority.
Bands are checked in order Uncertain, High, Moderate, Low (design plan section 2)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from investigator.contracts.assessments import RiskLevel
from investigator.contracts.common import CareSetting
from investigator.referrals.evidence import describe_value
from investigator.referrals.models import Referral
from investigator.referrals.schema import FIELD_SPECS, ReferralField
from investigator.rules.cutoffs import (
    BILLING_INTEGRITY_FLAGS,
    BILLING_PATTERN_SIGNALS,
    SCORED_SIGNALS,
    SHARED_CONTACT_FLAG,
    Cutoff,
    care_setting_for,
    cutoff_for,
)

# Elevated billing-pattern signals a High case needs, alongside a flag and elevated visits.
HIGH_MIN_ELEVATED_BILLING = 2
# Distinct scored numbers at Watch or above that make a case Moderate on their own.
MODERATE_MIN_WATCH_SIGNALS = 2

LOW_REASON = "No strong pattern in the supplied signals."


class SignalLevel(StrEnum):
    NORMAL = "normal"
    WATCH = "watch"
    ELEVATED = "elevated"
    CONTEXT_ONLY = "context_only"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class SignalMarker:
    field: ReferralField
    level: SignalLevel
    value: float | None
    cutoff: Cutoff | None
    citation_id: str

    @property
    def at_least_watch(self) -> bool:
        return self.level in (SignalLevel.WATCH, SignalLevel.ELEVATED)

    @property
    def elevated(self) -> bool:
        return self.level is SignalLevel.ELEVATED


@dataclass(frozen=True, slots=True)
class RuleBaseline:
    case_id: str
    care_setting: CareSetting | None
    risk: RiskLevel
    markers: tuple[SignalMarker, ...]
    integrity_flags: tuple[ReferralField, ...]
    shared_contact: bool
    unknown_inputs: tuple[ReferralField, ...]
    reasons: tuple[str, ...]
    citation_ids: tuple[str, ...]

    def marker(self, field: ReferralField) -> SignalMarker:
        return next(marker for marker in self.markers if marker.field is field)


def required_inputs(setting: CareSetting | None) -> tuple[ReferralField, ...]:
    """Values the rules need. Context-only signals, state and claim amount are not needed."""
    scored = (
        signal
        for signal in SCORED_SIGNALS
        if setting is None or cutoff_for(signal, setting) is not None
    )
    return (
        ReferralField.CARE_TYPE,
        *BILLING_INTEGRITY_FLAGS,
        SHARED_CONTACT_FLAG,
        *scored,
    )


def evaluate_baseline(referral: Referral) -> RuleBaseline:
    setting = care_setting_for(referral.care_type)
    markers = tuple(_marker(referral, signal, setting) for signal in SCORED_SIGNALS)
    unknown = tuple(
        name
        for name in required_inputs(setting)
        if name in referral.unknown_fields or (name is ReferralField.CARE_TYPE and setting is None)
    )
    integrity = tuple(name for name in BILLING_INTEGRITY_FLAGS if referral.flag(name))
    shared_contact = referral.flag(SHARED_CONTACT_FLAG) is True

    risk, reasons, cited = _classify(referral, markers, unknown, integrity, shared_contact)
    return RuleBaseline(
        case_id=referral.case_id,
        care_setting=setting,
        risk=risk,
        markers=markers,
        integrity_flags=integrity,
        shared_contact=shared_contact,
        unknown_inputs=unknown,
        reasons=tuple(reasons),
        citation_ids=tuple(dict.fromkeys(referral.citation_id(name) for name in cited)),
    )


def _marker(referral: Referral, signal: ReferralField, setting: CareSetting | None) -> SignalMarker:
    value = referral.number(signal)
    cutoff = cutoff_for(signal, setting) if setting is not None else None
    if setting is not None and cutoff is None:
        level = SignalLevel.CONTEXT_ONLY
    elif value is None or cutoff is None:
        level = SignalLevel.UNKNOWN
    elif value >= cutoff.elevated:
        level = SignalLevel.ELEVATED
    elif value >= cutoff.watch:
        level = SignalLevel.WATCH
    else:
        level = SignalLevel.NORMAL
    return SignalMarker(signal, level, value, cutoff, referral.citation_id(signal))


def _classify(
    referral: Referral,
    markers: tuple[SignalMarker, ...],
    unknown: tuple[ReferralField, ...],
    integrity: tuple[ReferralField, ...],
    shared_contact: bool,
) -> tuple[RiskLevel, list[str], list[ReferralField]]:
    if unknown:
        checks = ", ".join(_shown(referral, name) for name in unknown)
        return (
            RiskLevel.UNCERTAIN,
            [f"Check before relying on the rules: {checks}. A missing value is never read as 0."],
            list(unknown),
        )

    by_field = {marker.field: marker for marker in markers}
    visits = by_field[ReferralField.WEEKLY_VISIT_FREQUENCY]
    elevated_billing = [
        by_field[name] for name in BILLING_PATTERN_SIGNALS if by_field[name].elevated
    ]
    elevated = [marker for marker in markers if marker.elevated]
    watched = [marker for marker in markers if marker.at_least_watch]

    if integrity and visits.elevated and len(elevated_billing) >= HIGH_MIN_ELEVATED_BILLING:
        reasons = [
            f"Billing integrity flag: {_names(referral, integrity)}.",
            f"Elevated visit frequency: {_shown(referral, visits.field)}.",
            "Elevated billing patterns: "
            f"{_names(referral, [marker.field for marker in elevated_billing])}.",
        ]
        return (
            RiskLevel.HIGH,
            reasons,
            [*integrity, visits.field, *(m.field for m in elevated_billing)],
        )

    reasons = []
    cited: list[ReferralField] = []
    if integrity:
        reasons.append(f"Billing integrity flag: {_names(referral, integrity)}.")
        cited.extend(integrity)
    if shared_contact:
        reasons.append("Shared contact with the provider; check how they are connected.")
        cited.append(SHARED_CONTACT_FLAG)
    if elevated:
        reasons.append(f"Elevated: {_names(referral, [m.field for m in elevated])}.")
        cited.extend(marker.field for marker in elevated)
    watch_only = [marker for marker in watched if not marker.elevated]
    if len(watched) >= MODERATE_MIN_WATCH_SIGNALS and watch_only:
        reasons.append(f"At Watch: {_names(referral, [m.field for m in watch_only])}.")
        cited.extend(marker.field for marker in watch_only)
    if reasons:
        return RiskLevel.MODERATE, reasons, cited
    return RiskLevel.LOW, [LOW_REASON], []


def _shown(referral: Referral, name: ReferralField) -> str:
    return f"{FIELD_SPECS[name].label} ({describe_value(referral.field(name))})"


def _names(referral: Referral, names: list[ReferralField] | tuple[ReferralField, ...]) -> str:
    return ", ".join(_shown(referral, name) for name in names)
