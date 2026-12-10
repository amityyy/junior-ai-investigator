"""Strict parsers for referral values. A value that fails is reported, never coerced to 0."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from investigator.referrals.schema import CARE_TYPES, ValueKind

# Flags parse to bool, counts and cents to int, measures to float, dates to date.
ReferralValue = bool | int | float | str | date

MAX_KEY_LENGTH = 64

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_STATE_CODE = re.compile(r"[A-Z]{2}")
_CARE_TYPES = {name.casefold(): name for name in CARE_TYPES}


class InvalidValueError(ValueError):
    """The text is present but is not a valid value for its column."""


def parse_value(kind: ValueKind, text: str) -> ReferralValue:
    """Parse already-stripped, non-empty text for a column of the given kind."""
    match kind:
        case ValueKind.KEY:
            if len(text) > MAX_KEY_LENGTH:
                raise InvalidValueError(f"must be at most {MAX_KEY_LENGTH} characters")
            return text
        case ValueKind.DATE:
            return _parse_date(text)
        case ValueKind.CARE_TYPE:
            canonical = _CARE_TYPES.get(text.casefold())
            if canonical is None:
                raise InvalidValueError("is not a known care type")
            return canonical
        case ValueKind.STATE:
            code = text.upper()
            if not _STATE_CODE.fullmatch(code):
                raise InvalidValueError("must be a two-letter state code")
            return code
        case ValueKind.AMOUNT:
            return _parse_cents(text)
        case ValueKind.FLAG:
            flag = _whole_number(text)
            if flag not in (0, 1):
                raise InvalidValueError("must be 0 or 1")
            return flag == 1
        case ValueKind.COUNT:
            count = _whole_number(text)
            if count < 0:
                raise InvalidValueError("cannot be negative")
            return count
        case ValueKind.DISTANCE:
            distance = _decimal(text)
            if distance < 0:
                raise InvalidValueError("cannot be negative")
            return float(distance)
        case ValueKind.RATIO:
            ratio = _decimal(text)
            if not 0 <= ratio <= 1:
                raise InvalidValueError("must be between 0 and 1")
            return float(ratio)
        case ValueKind.PERCENT:
            percent = _decimal(text)
            # -100% would mean billing nothing at all, which cannot describe a real claim.
            if percent <= -100:
                raise InvalidValueError("must be greater than -100")
            return float(percent)


def _decimal(text: str) -> Decimal:
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise InvalidValueError("is not a number") from None
    if not number.is_finite():
        raise InvalidValueError("must be a finite number")
    return number


def _whole_number(text: str) -> int:
    number = _decimal(text)
    if number != number.to_integral_value():
        raise InvalidValueError("must be a whole number")
    return int(number)


def _parse_cents(text: str) -> int:
    dollars = _decimal(text)
    if dollars <= 0:
        raise InvalidValueError("must be greater than 0")
    cents = dollars * 100
    if cents != cents.to_integral_value():
        raise InvalidValueError("must have at most two decimal places")
    return int(cents)


def _parse_date(text: str) -> date:
    # fromisoformat also accepts forms like 20250803; require the plain YYYY-MM-DD form.
    if not _ISO_DATE.fullmatch(text):
        raise InvalidValueError("must be an ISO date (YYYY-MM-DD)")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise InvalidValueError("is not a real calendar date") from None
