"""Turn a referral into evidence items with E citations, exactly as supplied."""

from __future__ import annotations

from datetime import date

from investigator.contracts.cases import EvidenceItem, EvidenceValueStatus
from investigator.contracts.citations import CitationKind, CitationRef
from investigator.referrals.models import FieldValue, Referral
from investigator.referrals.schema import FIELD_SPECS, ReferralField, ValueKind

_MAX_LABEL = 200

EvidenceValue = str | int | float | bool | None


def evidence_items(referral: Referral) -> list[EvidenceItem]:
    """Every column in file order. Missing stays null; invalid keeps the raw text to inspect."""
    return [_item(referral, referral.field(name)) for name in ReferralField]


def evidence_citation(
    referral: Referral, name: ReferralField, label: str | None = None
) -> CitationRef:
    return CitationRef(
        citation_id=referral.citation_id(name),
        kind=CitationKind.CASE_EVIDENCE,
        label=_clip(label or FIELD_SPECS[name].label),
        case_id=referral.case_id,
    )


def describe_value(value: FieldValue) -> str:
    """Short display text such as ``yes``, ``0.42``, ``143% above`` or ``missing``, for reasons,
    messages and citation labels."""
    if value.status is EvidenceValueStatus.MISSING:
        return "missing"
    if value.status is EvidenceValueStatus.INVALID:
        return f"invalid ({value.raw})"
    return _text(value.field, _display_value(value))


def describe_item(item: EvidenceItem) -> str:
    """The same display text for an evidence item, e.g. from a saved assessment."""
    if item.value_status is EvidenceValueStatus.MISSING:
        return "missing"
    if item.value_status is EvidenceValueStatus.INVALID:
        return f"invalid ({item.value})"
    return _text(ReferralField(item.citation.citation_id.rsplit(":", 1)[1]), item.value)


def evidence_label(item: EvidenceItem) -> str:
    """A citation label such as ``Billing vs. peer average: 143% above``."""
    return _clip(f"{item.label}: {describe_item(item)}")


def _text(field: ReferralField, shown: EvidenceValue) -> str:
    if isinstance(shown, bool):
        return "yes" if shown else "no"
    if FIELD_SPECS[field].kind is ValueKind.PERCENT and isinstance(shown, int | float):
        # A signed difference from the peer average: 143 is 143% above it, not 143% of it.
        if shown == 0:
            return "0% (equal)"
        return f"{abs(shown):g}% {'above' if shown > 0 else 'below'}"
    if isinstance(shown, float):
        return f"{shown:g}"
    return str(shown)


def _item(referral: Referral, value: FieldValue) -> EvidenceItem:
    return EvidenceItem(
        citation=evidence_citation(referral, value.field),
        label=_clip(FIELD_SPECS[value.field].label),
        value=_display_value(value) if value.status is EvidenceValueStatus.PRESENT else value.raw,
        value_status=value.status,
    )


def _display_value(value: FieldValue) -> EvidenceValue:
    parsed = value.value
    if isinstance(parsed, date):
        return parsed.isoformat()
    if FIELD_SPECS[value.field].kind is ValueKind.AMOUNT and isinstance(parsed, int):
        # Cents back to dollars as text, so 5949.00 never becomes 5948.999 on screen.
        return f"{parsed // 100}.{parsed % 100:02d}"
    return parsed


def _clip(text: str) -> str:
    return text if len(text) <= _MAX_LABEL else f"{text[: _MAX_LABEL - 1]}…"
