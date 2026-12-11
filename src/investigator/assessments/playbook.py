"""The investigator playbook: which check an experienced investigator would ask for next.
Prototype checks, not procedures approved by a senior investigator (design plan section 3).
A check applies on facts only: a flag that is set, or a check that fits any billed service. The
AI chooses which to recommend."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from investigator.referrals.schema import ReferralField
from investigator.rules.report import CaseBaseline

PLAYBOOK_VERSION = "2026-12-11.1"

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


def _always(case: CaseBaseline) -> bool:
    return True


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
        applies=_always,
    ),
    PlaybookCheck(
        check_id="check_rate_basis",
        title="Check the rate basis",
        record_to_check="The applicable rate agreement and billed quantities",
        less_concerning_if="a documented flat rate or the actual service mix explains the pattern",
        more_concerning_if="the rates or quantities still do not match the agreement",
        fields=(_F.AMOUNT_VS_PEER_AVG_PCT, _F.ROUND_DOLLAR_BILLING_RATIO),
        applies=_always,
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
    """Checks that apply to this case, citing the fields each one would test: a set flag, or
    a number the case supplies. Whether a number is unusual is the AI's judgment."""
    matched = []
    for check in PLAYBOOK:
        if not check.applies(case):
            continue
        cited = tuple(
            case.referral.citation_id(field)
            for field in check.fields
            if case.referral.flag(field) is True or case.referral.number(field) is not None
        )
        matched.append(MatchedCheck(check, cited))
    return matched
