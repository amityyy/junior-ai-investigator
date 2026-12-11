"""Referral intake: read the supplied file, validate every cell and expose E-cited evidence."""

from investigator.referrals.csv_reader import (
    REFERRAL_SOURCE_ID,
    REFERRAL_SOURCE_NAME,
    load_referral_csv,
    parse_referral_csv,
)
from investigator.referrals.evidence import (
    describe_item,
    describe_value,
    evidence_citation,
    evidence_items,
    evidence_label,
)
from investigator.referrals.models import (
    FieldValue,
    IssueCode,
    Referral,
    ReferralBatch,
    ReferralBatchError,
    ReferralNotFoundError,
    ValidationIssue,
)
from investigator.referrals.reader import CsvReferralReader, ReferralReader
from investigator.referrals.schema import CARE_TYPES, FIELD_SPECS, ReferralField, ValueKind
from investigator.referrals.settings import (
    DEFAULT_REFERRALS_CSV,
    REFERRALS_CSV_ENV,
    ReferralSettings,
)

__all__ = [
    "CARE_TYPES",
    "DEFAULT_REFERRALS_CSV",
    "FIELD_SPECS",
    "REFERRALS_CSV_ENV",
    "REFERRAL_SOURCE_ID",
    "REFERRAL_SOURCE_NAME",
    "CsvReferralReader",
    "FieldValue",
    "IssueCode",
    "Referral",
    "ReferralBatch",
    "ReferralBatchError",
    "ReferralField",
    "ReferralNotFoundError",
    "ReferralReader",
    "ReferralSettings",
    "ValidationIssue",
    "ValueKind",
    "describe_item",
    "describe_value",
    "evidence_citation",
    "evidence_items",
    "evidence_label",
    "load_referral_csv",
    "parse_referral_csv",
]
