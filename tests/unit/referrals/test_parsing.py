from __future__ import annotations

from datetime import date

import pytest

from investigator.referrals.parsing import InvalidValueError, ReferralValue, parse_value
from investigator.referrals.schema import ValueKind


@pytest.mark.parametrize(
    ("kind", "text", "expected"),
    [
        (ValueKind.FLAG, "0", False),
        (ValueKind.FLAG, "1", True),
        (ValueKind.FLAG, "1.0", True),
        (ValueKind.COUNT, "0", 0),
        (ValueKind.COUNT, "14", 14),
        (ValueKind.DISTANCE, "0", 0.0),
        (ValueKind.DISTANCE, "12.5", 12.5),
        (ValueKind.RATIO, "0", 0.0),
        (ValueKind.RATIO, "1", 1.0),
        (ValueKind.RATIO, "0.25", 0.25),
        (ValueKind.PERCENT, "-99.9", -99.9),
        (ValueKind.PERCENT, "+50", 50.0),
        (ValueKind.AMOUNT, "5949", 594900),
        (ValueKind.AMOUNT, "5949.5", 594950),
        (ValueKind.AMOUNT, "0.01", 1),
        (ValueKind.DATE, "2026-02-28", date(2026, 2, 28)),
        (ValueKind.CARE_TYPE, "home health aide", "Home Health Aide"),
        (ValueKind.STATE, "tx", "TX"),
        (ValueKind.KEY, "LTC-2034786", "LTC-2034786"),
    ],
)
def test_parses_valid_values(kind: ValueKind, text: str, expected: ReferralValue) -> None:
    assert parse_value(kind, text) == expected


@pytest.mark.parametrize(
    ("kind", "text"),
    [
        (ValueKind.FLAG, "2"),
        (ValueKind.FLAG, "-1"),
        (ValueKind.FLAG, "0.5"),
        (ValueKind.FLAG, "yes"),
        (ValueKind.COUNT, "-1"),
        (ValueKind.COUNT, "2.5"),
        (ValueKind.DISTANCE, "-0.1"),
        (ValueKind.RATIO, "1.01"),
        (ValueKind.RATIO, "-0.01"),
        (ValueKind.RATIO, "NaN"),
        (ValueKind.PERCENT, "-100"),
        (ValueKind.PERCENT, "Infinity"),
        (ValueKind.PERCENT, "12%"),
        (ValueKind.AMOUNT, "0"),
        (ValueKind.AMOUNT, "-5"),
        (ValueKind.AMOUNT, "10.001"),
        (ValueKind.AMOUNT, "$100"),
        (ValueKind.DATE, "20250803"),
        (ValueKind.DATE, "08/03/2025"),
        (ValueKind.DATE, "2025-02-30"),
        (ValueKind.CARE_TYPE, "Hospice"),
        (ValueKind.STATE, "Texas"),
        (ValueKind.KEY, "x" * 65),
    ],
)
def test_rejects_invalid_values(kind: ValueKind, text: str) -> None:
    with pytest.raises(InvalidValueError):
        parse_value(kind, text)
