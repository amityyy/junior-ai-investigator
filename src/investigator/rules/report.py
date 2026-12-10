"""Run the baseline over a whole batch and count risk bands, lanes and lane amounts."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from investigator.contracts.assessments import RiskLevel
from investigator.contracts.cases import CaseHold, Lane
from investigator.referrals.models import Referral, ReferralBatch, ReferralNotFoundError
from investigator.rules.baseline import RuleBaseline, evaluate_baseline
from investigator.rules.safety import ClosureCheck, check_closure, lane_for, safety_holds


@dataclass(frozen=True, slots=True)
class CaseBaseline:
    referral: Referral
    baseline: RuleBaseline
    holds: tuple[CaseHold, ...]
    lane: Lane

    @property
    def case_id(self) -> str:
        return self.referral.case_id

    @property
    def risk(self) -> RiskLevel:
        return self.baseline.risk

    @property
    def closure(self) -> ClosureCheck:
        return check_closure(self.holds)


@dataclass(frozen=True, slots=True)
class BaselineReport:
    batch: ReferralBatch
    cases: tuple[CaseBaseline, ...]

    def get(self, case_id: str) -> CaseBaseline:
        for case in self.cases:
            if case.case_id == case_id:
                return case
        raise ReferralNotFoundError(case_id)

    @property
    def risk_counts(self) -> Mapping[RiskLevel, int]:
        counts = Counter(case.risk for case in self.cases)
        return MappingProxyType({risk: counts[risk] for risk in _RISK_ORDER})

    @property
    def lane_counts(self) -> Mapping[Lane, int]:
        counts = Counter(case.lane for case in self.cases)
        return MappingProxyType({lane: counts[lane] for lane in Lane})

    @property
    def lane_amount_cents(self) -> Mapping[Lane, int]:
        """Row amounts per lane, for context only; they are not unique-claim totals."""
        totals = dict.fromkeys(Lane, 0)
        for case in self.cases:
            totals[case.lane] += case.referral.claim_amount_cents or 0
        return MappingProxyType(totals)

    @property
    def held_cases(self) -> tuple[CaseBaseline, ...]:
        return tuple(case for case in self.cases if case.holds)


_RISK_ORDER = (RiskLevel.HIGH, RiskLevel.MODERATE, RiskLevel.LOW, RiskLevel.UNCERTAIN)


def evaluate_case(batch: ReferralBatch, case_id: str) -> CaseBaseline:
    referral = batch.get(case_id)
    baseline = evaluate_baseline(referral)
    holds = tuple(safety_holds(referral, baseline, batch.cases_sharing_claim_number(case_id)))
    return CaseBaseline(referral, baseline, holds, lane_for(baseline.risk, holds))


def evaluate_batch(batch: ReferralBatch) -> BaselineReport:
    cases = tuple(evaluate_case(batch, referral.case_id) for referral in batch.referrals)
    return BaselineReport(batch=batch, cases=cases)
