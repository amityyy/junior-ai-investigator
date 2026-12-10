from __future__ import annotations

from investigator.contracts.cases import EvidenceValueStatus
from investigator.contracts.citations import CitationKind
from investigator.referrals import ReferralField, describe_value, evidence_items, load_referral_csv
from tests.builders import batch_of, row
from tests.support import EDGE_CASES_CSV


def test_lists_every_field_in_file_order_with_deterministic_citations() -> None:
    referral = batch_of(row(case_id="C9700")).referrals[0]

    items = evidence_items(referral)

    assert [item.citation.citation_id for item in items] == [
        f"E:C9700:{field.value}" for field in ReferralField
    ]
    assert all(item.citation.kind is CitationKind.CASE_EVIDENCE for item in items)
    assert evidence_items(referral) == items


def test_shows_values_as_the_investigator_reads_them() -> None:
    referral = batch_of(row(claim_amount_usd="5949", duplicate_service_billed="1")).referrals[0]
    values = {item.citation.citation_id.split(":")[-1]: item for item in evidence_items(referral)}

    assert values["claim_amount_usd"].value == "5949.00"
    assert values["claim_date"].value == "2025-09-01"
    assert values["duplicate_service_billed"].value is True
    assert values["weekly_visit_frequency"].value == 3
    assert values["weekend_billing_ratio"].value == 0.05
    assert values["weekly_visit_frequency"].label == "Weekly visit frequency"


def test_missing_is_null_and_invalid_keeps_the_supplied_text() -> None:
    referral = load_referral_csv(EDGE_CASES_CSV).get("C9016")
    items = {item.citation.citation_id.split(":")[-1]: item for item in evidence_items(referral)}

    assert items["claim_date"].value_status is EvidenceValueStatus.INVALID
    assert items["claim_date"].value == "2025-13-40"
    assert items["claim_amount_usd"].value == "0"

    missing = load_referral_csv(EDGE_CASES_CSV).get("C9011")
    visits = evidence_items(missing)[7]
    assert visits.citation.citation_id == "E:C9011:weekly_visit_frequency"
    assert visits.value_status is EvidenceValueStatus.MISSING
    assert visits.value is None


def test_describes_values_for_reasons_and_labels() -> None:
    batch = load_referral_csv(EDGE_CASES_CSV)

    assert (
        describe_value(batch.get("C9006").field(ReferralField.MEMBER_PROVIDER_DISTANCE_MILES))
        == "500"
    )
    assert describe_value(batch.get("C9010").field(ReferralField.DUPLICATE_SERVICE_BILLED)) == "yes"
    assert (
        describe_value(batch.get("C9011").field(ReferralField.WEEKLY_VISIT_FREQUENCY)) == "missing"
    )
    assert (
        describe_value(batch.get("C9012").field(ReferralField.DUPLICATE_SERVICE_BILLED))
        == "invalid (2)"
    )
