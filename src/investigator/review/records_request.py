"""The editable records-request template, filled by code from the assessment and the review.
No model call, so it works without a key; it never implies a missing record was checked."""

from __future__ import annotations

from investigator.contracts.assessment_detail import (
    AssessmentRecord,
    HypothesisKind,
    LabeledFinding,
)
from investigator.contracts.cases import CaseDetail, HoldCode
from investigator.contracts.citations import CitationKind, CitationRef
from investigator.contracts.common import SourceAvailability, SourceKind, SourceStatus
from investigator.contracts.review import CaseNote

_SOURCE_REQUESTS: dict[SourceKind, str] = {
    SourceKind.PAYMENTS: "Payment and reversal history for the referred claim",
    SourceKind.POLICY: "Policy terms, benefit limits and the approved plan of care",
    SourceKind.INVESTIGATION_HISTORY: "Prior investigation records for this member and provider",
    SourceKind.DOCUMENTS: "Itemized invoices and dated service or attendance logs",
}

_HYPOTHESIS_LABELS = {
    HypothesisKind.LEGITIMATE: "Legitimate explanation",
    HypothesisKind.CONCERNING: "Concerning explanation",
}


def build_records_request(
    case: CaseDetail,
    record: AssessmentRecord,
    accepted: list[LabeledFinding],
    notes: list[CaseNote],
) -> str:
    """Only accepted findings appear; rejected and undecided ones are left out."""
    summary = record.summary
    lines = [
        f"# Records request: {case.case_id} (draft)",
        "",
        f"- Claim number: {case.claim_number}",
        f"- Care type: {case.care_type}",
        f"- Prepared from assessment `{summary.ref.assessment_id}`"
        f" ({_kind_label(summary.ref.kind.value)})",
        "- Template filled by code. Nothing is sent from this app: edit, save, then send it"
        " through your usual channel.",
        "",
        "## Why we are asking",
        "",
        summary.first_step or summary.takeaway,
        "",
    ]
    # Safety limits come first: a shared claim number or missing input is checked before anything.
    holds = [_hold_line(case, code, message) for code, message in _holds(case)]
    if holds:
        lines += ["## Safety limits to resolve first", "", *holds, ""]

    lines += ["## Records requested", ""]
    requested = [
        f"- [ ] {step.text}{_cite(step.evidence)}"
        for step in record.steps
        if not step.required_by_hold
    ]
    # Ask only for sources this app has not read, and say why; never word a gap as
    # "no records found".
    for source in case.sources:
        request = _SOURCE_REQUESTS.get(source.kind)
        if request is None or source.status is SourceStatus.AVAILABLE:
            continue
        requested.append(f"- [ ] {request} ({source.display_name}: {_source_status(source)})")
    lines += requested or ["- No further records are listed by the assessment."]

    lines += ["", "## What each result would mean", ""]
    if record.draft is None:
        lines.append(
            "- The rules-only fallback gives no explanations; decide what each record shows."
        )
    else:
        for hypothesis in record.draft.hypotheses:
            lines.append(
                f"- **{_HYPOTHESIS_LABELS[hypothesis.kind]}:** {hypothesis.explanation}"
                f" The record that decides it: {hypothesis.deciding_record.rstrip('.')}."
            )
        lines.append(f"- What would change the call: {record.draft.what_would_change_my_mind}")

    lines += ["", "## Findings the investigator accepted", ""]
    lines += [f"- {finding.text}{_cite(finding.evidence)}" for finding in accepted] or [
        "- None accepted yet."
    ]
    if notes:
        lines += [
            "",
            "## Investigator notes (the investigator's report, not verified evidence)",
            "",
        ]
        lines += [f"- {note.text} (`{note.citation_id}`)" for note in reversed(notes)]

    lines += ["", "## Evidence referenced", ""]
    cited: dict[str, str] = {}
    for ref in [*summary.citations, *(ref for finding in accepted for ref in finding.evidence)]:
        # Only E citations: guidance (K) explains a signal but is not evidence about this case.
        if ref.kind is CitationKind.CASE_EVIDENCE:
            cited.setdefault(ref.citation_id, ref.label)
    lines += [f"- {label} (`{cid}`)" for cid, label in cited.items()] or [
        "- No case evidence was cited."
    ]
    return "\n".join(lines) + "\n"


def _holds(case: CaseDetail) -> list[tuple[HoldCode, str]]:
    blocking = {HoldCode.SHARED_CLAIM_NUMBER, HoldCode.MISSING_REQUIRED_INPUT}
    return [(hold.code, hold.message) for hold in case.holds if hold.code in blocking]


def _hold_line(case: CaseDetail, code: HoldCode, message: str) -> str:
    if code is HoldCode.SHARED_CLAIM_NUMBER:
        return f"- [ ] Why claim number {case.claim_number} appears twice: {message}"
    return f"- [ ] The missing or invalid input: {message}"


def _source_status(source: SourceAvailability) -> str:
    if source.reason_code == "not_connected":
        return "not connected to this app"
    if source.reason_code == "not_supplied":
        return "not supplied yet"
    return source.status.value


def _cite(refs: list[CitationRef]) -> str:
    ids = [f"`{ref.citation_id}`" for ref in refs if ref.kind is CitationKind.CASE_EVIDENCE]
    return f" ({', '.join(ids)})" if ids else ""


def _kind_label(kind: str) -> str:
    return "AI draft" if kind == "ai_draft" else "rules-only fallback, AI draft unavailable"
