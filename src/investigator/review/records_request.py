"""The editable records-request template, filled by code from the case. No model call, so it
works without a key; it states what is missing and never implies a record was found."""

from __future__ import annotations

from investigator.contracts.cases import CaseDetail, HoldCode
from investigator.contracts.citations import CitationKind
from investigator.contracts.common import SourceKind, SourceStatus

_SOURCE_REQUESTS: dict[SourceKind, str] = {
    SourceKind.PAYMENTS: "Payment and reversal history for the referred claim",
    SourceKind.POLICY: "Policy terms, benefit limits and the approved plan of care",
    SourceKind.INVESTIGATION_HISTORY: "Prior investigation records for this member and provider",
    SourceKind.DOCUMENTS: "Itemized invoices and dated service or attendance logs",
}


def build_records_request(case: CaseDetail) -> str:
    assessment = case.current_assessment
    lines = [
        f"# Records request: {case.case_id} (draft)",
        "",
        f"- Claim number: {case.claim_number}",
        f"- Care type: {case.care_type}",
        f"- Prepared from assessment `{assessment.ref.assessment_id}`"
        f" ({_kind_label(assessment.ref.kind.value)})",
        "- Nothing is sent from this app. Edit, save, then send through your usual channel.",
        "",
        "## Why we are asking",
        "",
        assessment.first_step or assessment.takeaway,
        "",
        "## Records requested",
        "",
    ]
    # Safety limits come first: a shared claim number or missing input is checked before anything.
    for hold in case.holds:
        if hold.code is HoldCode.SHARED_CLAIM_NUMBER:
            lines.append(
                f"- [ ] Why claim number {case.claim_number} appears twice: {hold.message}"
            )
        elif hold.code is HoldCode.MISSING_REQUIRED_INPUT:
            lines.append(f"- [ ] The missing or invalid input: {hold.message}")
    # Ask only for sources this app has not read, and say why; never word a gap as
    # "no records found".
    for source in case.sources:
        request = _SOURCE_REQUESTS.get(source.kind)
        if request is None or source.status is SourceStatus.AVAILABLE:
            continue
        status = (
            "not connected to this app"
            if source.reason_code == "not_connected"
            else "not supplied yet"
            if source.reason_code == "not_supplied"
            else f"{source.status.value}"
        )
        lines.append(f"- [ ] {request} ({source.display_name}: {status})")
    lines += [
        "",
        "## What each result would mean",
        "",
        "For each record, note which explanation it would support or rule out, and what result"
        " would make the concern stronger or weaker.",
        "",
        "## Evidence referenced",
        "",
    ]
    # Only E citations: guidance (K) explains a signal but is not evidence about this case.
    evidence = [c for c in assessment.citations if c.kind is CitationKind.CASE_EVIDENCE]
    lines += [f"- {c.label} (`{c.citation_id}`)" for c in evidence] or [
        "- No case evidence was cited."
    ]
    return "\n".join(lines) + "\n"


def _kind_label(kind: str) -> str:
    return "AI draft" if kind == "ai_draft" else "rules-only fallback, AI draft unavailable"
