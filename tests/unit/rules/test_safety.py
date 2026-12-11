from __future__ import annotations

import pytest

from investigator.contracts.assessments import RiskLevel
from investigator.contracts.cases import CaseHold, HoldCode, Lane
from investigator.rules import check_closure, evaluate_batch, lane_for
from tests.builders import batch_of, row

SHARED = CaseHold(code=HoldCode.SHARED_CLAIM_NUMBER, message="repeated claim number")
MISSING = CaseHold(code=HoldCode.MISSING_REQUIRED_INPUT, message="visits missing")


@pytest.mark.parametrize(
    ("risk", "holds", "lane"),
    [
        (RiskLevel.HIGH, [], Lane.PRIORITY_REVIEW),
        (RiskLevel.MODERATE, [], Lane.VERIFY_NEXT),
        (RiskLevel.UNCERTAIN, [], Lane.VERIFY_NEXT),
        (RiskLevel.LOW, [], Lane.QUICK_REVIEW),
        (RiskLevel.LOW, [SHARED], Lane.VERIFY_NEXT),
        (RiskLevel.LOW, [MISSING], Lane.VERIFY_NEXT),
        (RiskLevel.HIGH, [SHARED], Lane.PRIORITY_REVIEW),
        (RiskLevel.MODERATE, [SHARED, MISSING], Lane.VERIFY_NEXT),
    ],
)
def test_lane_follows_risk_within_the_safety_limits(
    risk: RiskLevel, holds: list[CaseHold], lane: Lane
) -> None:
    assert lane_for(risk, holds) is lane


def test_a_lane_accepts_any_iterable_of_holds() -> None:
    assert lane_for(RiskLevel.LOW, iter([SHARED])) is Lane.VERIFY_NEXT


@pytest.mark.parametrize("hold", [SHARED, MISSING])
def test_each_supplied_data_hold_blocks_closure(hold: CaseHold) -> None:
    check = check_closure([hold])

    assert not check.allowed
    assert check.reasons == (hold.message,)


def test_a_case_without_holds_may_be_closed() -> None:
    assert check_closure([]).allowed


def test_both_cases_sharing_a_claim_number_are_held_and_linked() -> None:
    report = evaluate_batch(
        batch_of(
            row(case_id="C9901", claim_number="CLM-TWICE"),
            row(case_id="C9902", claim_number="CLM-TWICE"),
            row(case_id="C9903", claim_number="CLM-ONCE"),
        )
    )

    first, second, other = (report.get(case_id) for case_id in ("C9901", "C9902", "C9903"))
    assert first.holds[0].related_case_ids == ["C9902"]
    assert second.holds[0].related_case_ids == ["C9901"]
    assert "CLM-TWICE" in first.holds[0].message
    # One wording for the whole group, so the briefing reads the same whichever case it shows.
    assert first.holds[0].message == second.holds[0].message
    assert "C9901 and C9902" in first.holds[0].message
    assert not first.closure.allowed
    assert not second.closure.allowed
    assert other.holds == ()
    assert other.closure.allowed


def test_hold_messages_fit_the_contract_for_long_claim_numbers() -> None:
    claim = "C" * 64
    rows = [row(case_id=f"C99{n:02d}", claim_number=claim) for n in range(30)]

    hold = evaluate_batch(batch_of(*rows)).get("C9900").holds[0]

    assert len(hold.message) <= 200
    assert len(hold.related_case_ids) == 20
