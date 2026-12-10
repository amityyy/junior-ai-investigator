"""Read the referral CSV into a validated batch. File-level problems stop the load;
bad cells become missing or invalid values on that case only."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import MappingProxyType

from investigator.contracts.cases import EvidenceValueStatus
from investigator.contracts.common import CASE_ID_PATTERN
from investigator.referrals.models import (
    FieldValue,
    IssueCode,
    Referral,
    ReferralBatch,
    ReferralBatchError,
    ValidationIssue,
)
from investigator.referrals.parsing import InvalidValueError, parse_value
from investigator.referrals.schema import FIELD_SPECS, ReferralField

REFERRAL_SOURCE_ID = "referral_csv"
REFERRAL_SOURCE_NAME = "Referral file"

_CASE_ID = re.compile(CASE_ID_PATTERN)
_KEYS = (ReferralField.CASE_ID, ReferralField.CLAIM_NUMBER)


def load_referral_csv(path: Path) -> ReferralBatch:
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise _batch_error(IssueCode.FILE_NOT_FOUND, f"referral file not found: {path}") from None
    except OSError as exc:
        message = f"cannot read referral file {path}: {exc.strerror or exc}"
        raise _batch_error(IssueCode.UNREADABLE_FILE, message) from None
    return parse_referral_csv(data)


def parse_referral_csv(data: bytes) -> ReferralBatch:
    try:
        # utf-8-sig drops the byte-order mark that spreadsheet exports add.
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise _batch_error(IssueCode.UNREADABLE_FILE, "referral file is not UTF-8 text") from None

    reader = csv.reader(io.StringIO(text, newline=""))
    header = next((row for row in reader if _has_content(row)), None)
    if header is None:
        raise _batch_error(IssueCode.EMPTY_INPUT, "referral file is empty")
    columns = _read_header(header, reader.line_num)

    issues: list[ValidationIssue] = []
    referrals: list[Referral] = []
    first_line_for_case: dict[str, int] = {}
    for row in reader:
        if not _has_content(row):
            continue
        line_number = reader.line_num
        referral = _read_row(row, line_number, columns, issues)
        if referral is None:
            continue
        first_line = first_line_for_case.setdefault(referral.case_id, line_number)
        if first_line != line_number:
            issues.append(
                ValidationIssue(
                    IssueCode.DUPLICATE_CASE_ID,
                    f"case ID {referral.case_id} also appears on line {first_line}",
                    blocking=True,
                    line_number=line_number,
                    case_id=referral.case_id,
                    field=ReferralField.CASE_ID,
                )
            )
            continue
        referrals.append(referral)

    if not referrals and not any(issue.blocking for issue in issues):
        raise _batch_error(IssueCode.EMPTY_INPUT, "referral file has a header but no referrals")
    if any(issue.blocking for issue in issues):
        raise ReferralBatchError(issues)
    return ReferralBatch(
        source_id=REFERRAL_SOURCE_ID,
        source_name=REFERRAL_SOURCE_NAME,
        fingerprint=hashlib.sha256(data).hexdigest(),
        referrals=tuple(referrals),
        issues=tuple(issues),
    )


def _read_header(header: Sequence[str], line_number: int) -> Mapping[ReferralField, int]:
    issues: list[ValidationIssue] = []
    columns: dict[ReferralField, int] = {}
    for index, cell in enumerate(header):
        name = cell.strip().lower()
        try:
            field = ReferralField(name)
        except ValueError:
            message = f"unexpected column {cell.strip()!r}"
            issues.append(_header_issue(IssueCode.UNKNOWN_HEADER, message, line_number))
            continue
        if field in columns:
            message = f"column {name!r} appears more than once"
            issues.append(_header_issue(IssueCode.DUPLICATE_HEADER, message, line_number, field))
            continue
        columns[field] = index
    for field in ReferralField:
        if field not in columns:
            message = f"required column {field.value!r} is missing"
            issues.append(_header_issue(IssueCode.MISSING_HEADER, message, line_number, field))
    if issues:
        raise ReferralBatchError(issues)
    return MappingProxyType(columns)


def _read_row(
    row: Sequence[str],
    line_number: int,
    columns: Mapping[ReferralField, int],
    issues: list[ValidationIssue],
) -> Referral | None:
    raw_case_id = _cell(row, columns[ReferralField.CASE_ID])
    case_id = raw_case_id if raw_case_id and _CASE_ID.fullmatch(raw_case_id) else None
    if len(row) > len(columns):
        issues.append(
            ValidationIssue(
                IssueCode.EXTRA_CELLS,
                f"row has {len(row)} cells but the header has {len(columns)}",
                blocking=True,
                line_number=line_number,
                case_id=case_id,
            )
        )
        return None

    values: dict[ReferralField, FieldValue] = {}
    for field in ReferralField:
        index = columns[field]
        values[field] = _read_cell(field, _cell(row, index), line_number, index + 1)

    key_problems = [_key_issue(values[key], line_number, case_id) for key in _KEYS]
    blocking = [issue for issue in key_problems if issue is not None]
    if case_id is None and raw_case_id and not blocking:
        blocking.append(
            ValidationIssue(
                IssueCode.INVALID_KEY,
                "case ID may use only letters, digits, '_' and '-' (64 characters at most)",
                blocking=True,
                line_number=line_number,
                field=ReferralField.CASE_ID,
            )
        )
    if blocking or case_id is None:
        issues.extend(blocking)
        return None

    for value in values.values():
        if value.status is not EvidenceValueStatus.PRESENT:
            issues.append(_value_issue(value, case_id))
    claim_number = values[ReferralField.CLAIM_NUMBER].raw
    if claim_number is None:
        return None
    return Referral(
        case_id=case_id,
        claim_number=claim_number,
        source_id=REFERRAL_SOURCE_ID,
        line_number=line_number,
        fields=MappingProxyType(values),
    )


def _read_cell(field: ReferralField, raw: str | None, line: int, column: int) -> FieldValue:
    if raw is None:
        return FieldValue(field, None, None, EvidenceValueStatus.MISSING, line, column)
    try:
        value = parse_value(FIELD_SPECS[field].kind, raw)
    except InvalidValueError as exc:
        return FieldValue(
            field, raw, None, EvidenceValueStatus.INVALID, line, column, problem=str(exc)
        )
    return FieldValue(field, raw, value, EvidenceValueStatus.PRESENT, line, column)


def _key_issue(value: FieldValue, line: int, case_id: str | None) -> ValidationIssue | None:
    label = FIELD_SPECS[value.field].label.lower()
    if value.status is EvidenceValueStatus.MISSING:
        code, message = IssueCode.MISSING_KEY, f"{label} is required"
    elif value.status is EvidenceValueStatus.INVALID:
        code, message = IssueCode.INVALID_KEY, f"{label} {value.problem}"
    else:
        return None
    return ValidationIssue(
        code, message, blocking=True, line_number=line, case_id=case_id, field=value.field
    )


def _value_issue(value: FieldValue, case_id: str) -> ValidationIssue:
    label = FIELD_SPECS[value.field].label
    if value.status is EvidenceValueStatus.MISSING:
        code, message = IssueCode.MISSING_VALUE, f"{label} is blank"
    else:
        code, message = IssueCode.INVALID_VALUE, f"{label} {value.raw!r} {value.problem}"
    return ValidationIssue(
        code,
        message,
        blocking=False,
        line_number=value.line_number,
        case_id=case_id,
        field=value.field,
    )


def _cell(row: Sequence[str], index: int) -> str | None:
    # A short row is treated as blank trailing cells, so those values read as missing.
    text = row[index].strip() if index < len(row) else ""
    return text or None


def _has_content(row: Sequence[str]) -> bool:
    return any(cell.strip() for cell in row)


def _header_issue(
    code: IssueCode, message: str, line: int, field: ReferralField | None = None
) -> ValidationIssue:
    return ValidationIssue(code, message, blocking=True, line_number=line, field=field)


def _batch_error(code: IssueCode, message: str) -> ReferralBatchError:
    return ReferralBatchError([ValidationIssue(code, message, blocking=True)])
