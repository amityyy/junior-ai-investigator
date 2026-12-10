"""Validated referral records. Every field keeps its CSV line and column for provenance."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from types import MappingProxyType

from investigator.contracts.cases import EvidenceValueStatus
from investigator.contracts.citations import case_evidence_citation
from investigator.referrals.parsing import ReferralValue
from investigator.referrals.schema import ReferralField


class IssueCode(StrEnum):
    FILE_NOT_FOUND = "file_not_found"
    UNREADABLE_FILE = "unreadable_file"
    EMPTY_INPUT = "empty_input"
    MISSING_HEADER = "missing_header"
    DUPLICATE_HEADER = "duplicate_header"
    UNKNOWN_HEADER = "unknown_header"
    EXTRA_CELLS = "extra_cells"
    MISSING_KEY = "missing_key"
    INVALID_KEY = "invalid_key"
    DUPLICATE_CASE_ID = "duplicate_case_id"
    MISSING_VALUE = "missing_value"
    INVALID_VALUE = "invalid_value"


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """A problem found while reading. Blocking issues stop the whole batch."""

    code: IssueCode
    message: str
    blocking: bool
    line_number: int | None = None
    case_id: str | None = None
    field: ReferralField | None = None

    def describe(self) -> str:
        where = [f"line {self.line_number}"] if self.line_number is not None else []
        if self.case_id is not None:
            where.append(self.case_id)
        prefix = f"{', '.join(where)}: " if where else ""
        return f"{prefix}{self.message}"


class ReferralBatchError(Exception):
    """The referral file cannot be used as a batch (missing, empty, wrong headers, bad keys)."""

    def __init__(self, issues: Sequence[ValidationIssue]) -> None:
        self.issues = tuple(issues)
        blocking = [issue for issue in self.issues if issue.blocking] or list(self.issues)
        super().__init__("; ".join(issue.describe() for issue in blocking))


class ReferralNotFoundError(LookupError):
    def __init__(self, case_id: str) -> None:
        super().__init__(case_id)
        self.case_id = case_id


@dataclass(frozen=True, slots=True)
class FieldValue:
    """One cell after validation. ``value`` is None unless the status is present."""

    field: ReferralField
    raw: str | None
    value: ReferralValue | None
    status: EvidenceValueStatus
    line_number: int
    column_number: int
    problem: str | None = None

    def __post_init__(self) -> None:
        present = self.status is EvidenceValueStatus.PRESENT
        if present != (self.value is not None):
            raise ValueError(f"{self.field}: only a present value may carry a parsed value")
        if self.status is EvidenceValueStatus.MISSING and self.raw is not None:
            raise ValueError(f"{self.field}: a missing value has no raw text")
        if (self.status is EvidenceValueStatus.INVALID) != (self.problem is not None):
            raise ValueError(f"{self.field}: only an invalid value explains a problem")


@dataclass(frozen=True, slots=True)
class Referral:
    case_id: str
    claim_number: str
    source_id: str
    line_number: int
    fields: Mapping[ReferralField, FieldValue]

    def field(self, name: ReferralField) -> FieldValue:
        return self.fields[name]

    def citation_id(self, name: ReferralField) -> str:
        return case_evidence_citation(self.case_id, name.value)

    def flag(self, name: ReferralField) -> bool | None:
        value = self.fields[name].value
        return value if isinstance(value, bool) else None

    def number(self, name: ReferralField) -> float | None:
        value = self.fields[name].value
        # bool is an int subclass; a flag is never a measurement.
        if isinstance(value, bool) or not isinstance(value, int | float):
            return None
        return float(value)

    def text(self, name: ReferralField) -> str | None:
        value = self.fields[name].value
        return value if isinstance(value, str) else None

    @property
    def care_type(self) -> str | None:
        return self.text(ReferralField.CARE_TYPE)

    @property
    def claim_date(self) -> date | None:
        value = self.fields[ReferralField.CLAIM_DATE].value
        return value if isinstance(value, date) else None

    @property
    def claim_amount_cents(self) -> int | None:
        value = self.fields[ReferralField.CLAIM_AMOUNT_USD].value
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    @property
    def unknown_fields(self) -> tuple[ReferralField, ...]:
        return tuple(
            name
            for name, value in self.fields.items()
            if value.status is not EvidenceValueStatus.PRESENT
        )


@dataclass(frozen=True, slots=True)
class ReferralBatch:
    """All referrals from one file, plus the non-blocking issues found while reading it."""

    source_id: str
    source_name: str
    fingerprint: str
    referrals: tuple[Referral, ...]
    issues: tuple[ValidationIssue, ...] = ()
    _by_case_id: Mapping[str, Referral] = field(init=False, repr=False, compare=False)
    _claim_groups: Mapping[str, tuple[str, ...]] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        by_case_id = {referral.case_id: referral for referral in self.referrals}
        if len(by_case_id) != len(self.referrals):
            raise ValueError("case IDs in a batch must be unique")
        groups: defaultdict[str, list[str]] = defaultdict(list)
        for referral in self.referrals:
            groups[referral.claim_number].append(referral.case_id)
        repeated = {claim: tuple(ids) for claim, ids in groups.items() if len(ids) > 1}
        # Frozen dataclass: set derived indexes once, at construction.
        object.__setattr__(self, "_by_case_id", MappingProxyType(by_case_id))
        object.__setattr__(self, "_claim_groups", MappingProxyType(repeated))

    def get(self, case_id: str) -> Referral:
        try:
            return self._by_case_id[case_id]
        except KeyError:
            raise ReferralNotFoundError(case_id) from None

    @property
    def claim_number_count(self) -> int:
        return len({referral.claim_number for referral in self.referrals})

    @property
    def shared_claim_numbers(self) -> Mapping[str, tuple[str, ...]]:
        """Claim numbers that appear on more than one referral, with their case IDs."""
        return self._claim_groups

    def cases_sharing_claim_number(self, case_id: str) -> tuple[str, ...]:
        """Other referrals with the same claim number. Linked for checking, never merged."""
        referral = self.get(case_id)
        group = self._claim_groups.get(referral.claim_number, ())
        return tuple(other for other in group if other != case_id)
