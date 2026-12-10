"""The investigator playbook: which check an experienced investigator would ask for next.
Prototype checks, not procedures approved by a senior investigator (design plan section 3)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from investigator.referrals.schema import ReferralField
from investigator.rules.baseline import RuleBaseline, SignalLevel
from investigator.rules.report import CaseBaseline

PLAYBOOK_VERSION = "2026-12-09.1"

_F = ReferralField


@dataclass(frozen=True, slots=True)
class PlaybookCheck:
    check_id: str
    title: str
    record_to_check: str
    less_concerning_if: str
    more_concerning_if: str
    fields: tuple[ReferralField, ...]
    applies: Callable[[CaseBaseline], bool]


@dataclass(frozen=True, slots=True)
class MatchedCheck:
    check: PlaybookCheck
    citation_ids: tuple[str, ...]


def _flag(field: ReferralField) -> Callable[[CaseBaseline], bool]:
    return lambda case: case.referral.flag(field) is True


def _at_watch(*fields: ReferralField) -> Callable[[RuleBaseline], bool]:
    return lambda baseline: any(baseline.marker(field).at_least_watch for field in fields)


def _timing(case: CaseBaseline) -> bool:
    signals = (
        _F.WEEKLY_VISIT_FREQUENCY,
        _F.MEMBER_PROVIDER_DISTANCE_MILES,
        _F.WEEKEND_BILLING_RATIO,
    )
    return case.referral.flag(_F.SERVICE_OVERLAP_OTHER_PROVIDER) is True or _at_watch(*signals)(
        case.baseline
    )


PLAYBOOK: tuple[PlaybookCheck, ...] = (
    PlaybookCheck(
        check_id="reconcile_billed_lines",
        title="Reconcile billed lines",
        record_to_check="Original and corrected service lines with payment history",
        less_concerning_if="the later line corrects the first and there was no second net payment",
        more_concerning_if="both lines were paid separately for the same verified service",
        fields=(_F.DUPLICATE_SERVICE_BILLED,),
        applies=_flag(_F.DUPLICATE_SERVICE_BILLED),
    ),
    PlaybookCheck(
        check_id="verify_service_timing",
        title="Verify service timing and units",
        record_to_check="Dated service or attendance logs against billed quantities and locations",
        less_concerning_if="two different services were delivered or an office address explains it",
        more_concerning_if="both bills cover the same service at the same time or logs do not "
        "support the billed quantities",
        fields=(
            _F.SERVICE_OVERLAP_OTHER_PROVIDER,
            _F.WEEKLY_VISIT_FREQUENCY,
            _F.MEMBER_PROVIDER_DISTANCE_MILES,
            _F.WEEKEND_BILLING_RATIO,
        ),
        applies=_timing,
    ),
    PlaybookCheck(
        check_id="check_rate_basis",
        title="Check the rate basis",
        record_to_check="The applicable rate agreement and billed quantities",
        less_concerning_if="a documented flat rate or the actual service mix explains the pattern",
        more_concerning_if="the rates or quantities still do not match the agreement",
        fields=(_F.AMOUNT_VS_PEER_AVG_PCT, _F.ROUND_DOLLAR_BILLING_RATIO),
        applies=lambda case: _at_watch(_F.AMOUNT_VS_PEER_AVG_PCT, _F.ROUND_DOLLAR_BILLING_RATIO)(
            case.baseline
        ),
    ),
    PlaybookCheck(
        check_id="verify_contact_match",
        title="Verify the contact match",
        record_to_check="Which contact field matched, who owns it and how it is used",
        less_concerning_if="it is a shared office contact",
        more_concerning_if="a personal contact was reused without explanation",
        fields=(_F.SHARED_CONTACT_WITH_PROVIDER,),
        applies=_flag(_F.SHARED_CONTACT_WITH_PROVIDER),
    ),
)

CHECK_IDS = frozenset(check.check_id for check in PLAYBOOK)


def matching_checks(case: CaseBaseline) -> list[MatchedCheck]:
    """Checks that apply to this case, with the evidence that made each one apply."""
    matched = []
    for check in PLAYBOOK:
        if not check.applies(case):
            continue
        # Cite only the fields that are actually flagged or at Watch, not every listed field.
        cited = tuple(
            case.referral.citation_id(field)
            for field in check.fields
            if case.referral.flag(field) is True
            or (field in _MARKED and case.baseline.marker(field).level in _NOTABLE)
        )
        matched.append(MatchedCheck(check, cited))
    return matched


_MARKED = {
    _F.WEEKLY_VISIT_FREQUENCY,
    _F.MEMBER_PROVIDER_DISTANCE_MILES,
    _F.WEEKEND_BILLING_RATIO,
    _F.AMOUNT_VS_PEER_AVG_PCT,
    _F.ROUND_DOLLAR_BILLING_RATIO,
}
_NOTABLE = {SignalLevel.WATCH, SignalLevel.ELEVATED}
