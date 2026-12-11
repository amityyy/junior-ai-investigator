"""Columns of the referral file, in file order, with how each is labeled and parsed."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ReferralField(StrEnum):
    CASE_ID = "case_id"
    CLAIM_NUMBER = "claim_number"
    CLAIM_DATE = "claim_date"
    CARE_TYPE = "care_type"
    CLAIM_AMOUNT_USD = "claim_amount_usd"
    STATE = "state"
    DUPLICATE_SERVICE_BILLED = "duplicate_service_billed"
    WEEKLY_VISIT_FREQUENCY = "weekly_visit_frequency"
    MEMBER_PROVIDER_DISTANCE_MILES = "member_provider_distance_miles"
    PRIOR_CLAIMS_LAST_12MO = "prior_claims_last_12mo"
    SHARED_CONTACT_WITH_PROVIDER = "shared_contact_with_provider"
    WEEKEND_BILLING_RATIO = "weekend_billing_ratio"
    AMOUNT_VS_PEER_AVG_PCT = "amount_vs_peer_avg_pct"
    ROUND_DOLLAR_BILLING_RATIO = "round_dollar_billing_ratio"
    RECENT_POLICY_CHANGE_FLAG = "recent_policy_change_flag"
    SERVICE_OVERLAP_OTHER_PROVIDER = "service_overlap_other_provider"


class ValueKind(StrEnum):
    KEY = "key"
    DATE = "date"
    CARE_TYPE = "care_type"
    STATE = "state"
    AMOUNT = "amount"
    FLAG = "flag"
    COUNT = "count"
    DISTANCE = "distance"
    RATIO = "ratio"
    PERCENT = "percent"


@dataclass(frozen=True, slots=True)
class FieldSpec:
    field: ReferralField
    label: str
    kind: ValueKind


_F = ReferralField
_K = ValueKind

FIELD_SPECS: dict[ReferralField, FieldSpec] = {
    spec.field: spec
    for spec in (
        FieldSpec(_F.CASE_ID, "Case ID", _K.KEY),
        FieldSpec(_F.CLAIM_NUMBER, "Claim number", _K.KEY),
        FieldSpec(_F.CLAIM_DATE, "Claim date", _K.DATE),
        FieldSpec(_F.CARE_TYPE, "Care type", _K.CARE_TYPE),
        FieldSpec(_F.CLAIM_AMOUNT_USD, "Claim amount (USD)", _K.AMOUNT),
        FieldSpec(_F.STATE, "State", _K.STATE),
        FieldSpec(_F.DUPLICATE_SERVICE_BILLED, "Duplicate service billed", _K.FLAG),
        FieldSpec(_F.WEEKLY_VISIT_FREQUENCY, "Weekly visit frequency", _K.COUNT),
        FieldSpec(
            _F.MEMBER_PROVIDER_DISTANCE_MILES, "Member-provider distance (miles)", _K.DISTANCE
        ),
        FieldSpec(_F.PRIOR_CLAIMS_LAST_12MO, "Prior claims in last 12 months", _K.COUNT),
        FieldSpec(_F.SHARED_CONTACT_WITH_PROVIDER, "Shared contact with provider", _K.FLAG),
        FieldSpec(_F.WEEKEND_BILLING_RATIO, "Weekend billing ratio", _K.RATIO),
        # The value is a signed percent difference ("143% above"), never "N% of the average".
        FieldSpec(_F.AMOUNT_VS_PEER_AVG_PCT, "Billing vs. peer average", _K.PERCENT),
        FieldSpec(_F.ROUND_DOLLAR_BILLING_RATIO, "Round-dollar billing ratio", _K.RATIO),
        FieldSpec(_F.RECENT_POLICY_CHANGE_FLAG, "Recent policy change", _K.FLAG),
        FieldSpec(
            _F.SERVICE_OVERLAP_OTHER_PROVIDER, "Service overlap with another provider", _K.FLAG
        ),
    )
}

# Care types seen in the supplied file; anything else is an unknown care setting.
CARE_TYPES = (
    "Adult Day Care",
    "Home Health Aide",
    "In-Home Care",
    "Assisted Living",
    "Skilled Nursing",
)


def label(field: ReferralField) -> str:
    return FIELD_SPECS[field].label
