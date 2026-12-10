from __future__ import annotations

from datetime import UTC, datetime

import pytest

from investigator.assessments.triage import Triage
from investigator.referrals import load_referral_csv
from investigator.rules import BaselineReport, evaluate_batch
from tests.support import EDGE_CASES_CSV
from tests.unit.assessments.fakes import FakeKnowledge, FakeModel

GENERATED_AT = datetime(2026, 1, 15, 9, 30, tzinfo=UTC)


@pytest.fixture
def report() -> BaselineReport:
    """The synthetic edge cases: C9002 is High; C9009 shares a claim number with C9010."""
    return evaluate_batch(load_referral_csv(EDGE_CASES_CSV))


def make_triage(model: FakeModel, knowledge: FakeKnowledge | None = None) -> Triage:
    return Triage(model=model, knowledge=knowledge, corpus=None, clock=lambda: GENERATED_AT)
