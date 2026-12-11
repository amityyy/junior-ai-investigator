"""Safety limits that hold regardless of who rates the case, and the lane they allow.
Assessments add the low-call hold (assessments/build.py) and reuse lane_for with the AI's risk."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from investigator.contracts.assessments import RiskLevel
from investigator.contracts.cases import CaseHold, HoldCode, Lane
from investigator.referrals.evidence import describe_value
from investigator.referrals.models import Referral
from investigator.referrals.schema import FIELD_SPECS
from investigator.rules.baseline import RuleBaseline

_MAX_MESSAGE = 200
_MAX_RELATED = 20

RISK_LANES = {
    RiskLevel.HIGH: Lane.PRIORITY_REVIEW,
    RiskLevel.MODERATE: Lane.VERIFY_NEXT,
    RiskLevel.UNCERTAIN: Lane.VERIFY_NEXT,
    RiskLevel.LOW: Lane.QUICK_REVIEW,
}

# Holds that stop an investigator from recording "No further SIU work".
CLOSURE_BLOCKING_HOLDS = frozenset({HoldCode.SHARED_CLAIM_NUMBER, HoldCode.MISSING_REQUIRED_INPUT})


@dataclass(frozen=True, slots=True)
class ClosureCheck:
    allowed: bool
    blocking_holds: tuple[CaseHold, ...]

    @property
    def reasons(self) -> tuple[str, ...]:
        return tuple(hold.message for hold in self.blocking_holds)


def safety_holds(
    referral: Referral, baseline: RuleBaseline, shared_claim_with: Sequence[str] = ()
) -> list[CaseHold]:
    """Holds from the supplied data: a repeated claim number and inputs the rules need."""
    holds: list[CaseHold] = []
    if shared_claim_with:
        others = sorted(shared_claim_with)
        # Worded for the whole group, so it reads the same on each case and in the briefing.
        holds.append(
            CaseHold(
                code=HoldCode.SHARED_CLAIM_NUMBER,
                message=_clip(
                    f"Claim number {referral.claim_number} appears on "
                    f"{_and(sorted([referral.case_id, *others]))}. Check why before closing "
                    "either one; each is assessed on its own data."
                ),
                related_case_ids=others[:_MAX_RELATED],
            )
        )
    if baseline.unknown_inputs:
        checks = ", ".join(
            f"{FIELD_SPECS[name].label} ({describe_value(referral.field(name))})"
            for name in baseline.unknown_inputs
        )
        holds.append(
            CaseHold(
                code=HoldCode.MISSING_REQUIRED_INPUT,
                message=_clip(f"Check before closing: {checks}."),
            )
        )
    return holds


def lane_for(risk: RiskLevel, holds: Iterable[CaseHold]) -> Lane:
    """Any hold keeps a case out of Quick review; Priority review is never lowered."""
    lane = RISK_LANES[risk]
    if lane is Lane.QUICK_REVIEW and any(True for _ in holds):
        return Lane.VERIFY_NEXT
    return lane


def check_closure(holds: Iterable[CaseHold]) -> ClosureCheck:
    blocking = tuple(hold for hold in holds if hold.code in CLOSURE_BLOCKING_HOLDS)
    return ClosureCheck(allowed=not blocking, blocking_holds=blocking)


def _and(case_ids: list[str]) -> str:
    return case_ids[0] if len(case_ids) == 1 else f"{', '.join(case_ids[:-1])} and {case_ids[-1]}"


def _clip(text: str) -> str:
    return text if len(text) <= _MAX_MESSAGE else f"{text[: _MAX_MESSAGE - 1]}…"
