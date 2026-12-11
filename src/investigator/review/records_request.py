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
from investigator.referrals.evidence import evidence_label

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
    """Only accepted findings appear; rejected and undecided ones are left out. Records to
    request (what goes out) are kept apart from the investigator's own checks (what stays in)."""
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
        summary.takeaway,
        "",
    ]
    # Safety limits come first: a shared claim number or missing input is checked before anything.
    holds = [f"- [ ] {message}" for message in _hold_messages(case)]
    if holds:
        lines += ["## Safety limits to resolve first", "", *holds, ""]

    lines += ["## Records to request", ""]
    lines += _records(case, record) or ["- No records are listed by the assessment."]

    lines += [
        "",
        "## Checks for the investigator",
        "",
        "Internal steps from the assessment. They are not part of the request.",
        "",
    ]
    lines += [
        f"- [ ] {step.text}{_cite(step.evidence)}"
        for step in record.steps
        if not step.required_by_hold
    ] or ["- No further checks are listed."]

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
    # Labels come from the live case evidence, so every value reads the current way.
    live = {item.citation.citation_id: evidence_label(item) for item in case.evidence}
    cited: dict[str, str] = {}
    for ref in [*summary.citations, *(ref for finding in accepted for ref in finding.evidence)]:
        # Only E citations: guidance (K) explains a signal but is not evidence about this case.
        if ref.kind is CitationKind.CASE_EVIDENCE:
            cited.setdefault(ref.citation_id, live.get(ref.citation_id, ref.label))
    lines += [f"- {label} (`{cid}`)" for cid, label in cited.items()] or [
        "- No case evidence was cited."
    ]
    return "\n".join(lines) + "\n"


def _records(case: CaseDetail, record: AssessmentRecord) -> list[str]:
    """The records that decide the AI's explanations, then sources this app has not read."""
    wanted: dict[str, str] = {}
    for hypothesis in record.draft.hypotheses if record.draft else []:
        text = hypothesis.deciding_record.strip().rstrip(".")
        wanted.setdefault(text.lower(), f"- [ ] {text}")
    # Ask only for sources this app has not read, and say why; never word a gap as
    # "no records found".
    for source in case.sources:
        request = _SOURCE_REQUESTS.get(source.kind)
        if request is None or source.status is SourceStatus.AVAILABLE:
            continue
        wanted.setdefault(
            request.lower(), f"- [ ] {request} ({source.display_name}: {_source_status(source)})"
        )
    return list(wanted.values())


def _hold_messages(case: CaseDetail) -> list[str]:
    blocking = {HoldCode.SHARED_CLAIM_NUMBER, HoldCode.MISSING_REQUIRED_INPUT}
    return [hold.message for hold in case.holds if hold.code in blocking]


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
