"""Everything the model may see about one case: supplied evidence with E citations, where each
signal sits among referred cases of the same care setting, data checks, source statuses and the
playbook checks that apply. Never a cutoff, a checklist level or the rule baseline's band."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from investigator.assessments.playbook import MatchedCheck, matching_checks
from investigator.assessments.signal_context import SIGNALS, BatchSignals
from investigator.contracts.cases import EvidenceItem, EvidenceValueStatus
from investigator.contracts.common import SourceAvailability
from investigator.contracts.documents import DocumentPage
from investigator.contracts.signal_guide import SignalContext, SignalGuide
from investigator.referrals.evidence import evidence_items
from investigator.referrals.schema import FIELD_SPECS, ReferralField, ValueKind
from investigator.rules.report import CaseBaseline

# Numbers in model text are checked against these; tokens glued to letters (C1050) are skipped.
NUMBER = re.compile(r"(?<![A-Za-z0-9.])[-+]?\d+(?:,\d{3})*(?:\.\d+)?")
# Small counts ("2 flags", "step 1") are allowed even though no field holds them.
_SMALL_COUNTS = frozenset(Decimal(n) for n in (1, 2, 3))

CONTEXT_NOTE = (
    "Positions compare this case with the other referred cases of the same care setting in this "
    "file. Every case here was already flagged, and no outcomes are known, so a position says "
    "how unusual a value is in this queue, not whether it is improper."
)


@dataclass(frozen=True, slots=True)
class CasePack:
    case: CaseBaseline
    evidence: tuple[EvidenceItem, ...]
    sources: tuple[SourceAvailability, ...]
    checks: tuple[MatchedCheck, ...]
    # Where each known signal sits among same-setting cases, in display order.
    context: tuple[tuple[ReferralField, SignalContext], ...] = ()
    guide: SignalGuide | None = None
    # Uploaded pages with text, used on reassessment as investigator-supplied D evidence.
    documents: tuple[DocumentPage, ...] = ()
    _by_id: dict[str, EvidenceItem] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        by_id = {item.citation.citation_id: item for item in self.evidence}
        object.__setattr__(self, "_by_id", by_id)

    @property
    def case_id(self) -> str:
        return self.case.case_id

    @property
    def peer_amount_delta(self) -> float | None:
        return self.case.referral.number(ReferralField.AMOUNT_VS_PEER_AVG_PCT)

    def evidence_item(self, citation_id: str) -> EvidenceItem | None:
        return self._by_id.get(citation_id)

    def document_page(self, citation_id: str) -> DocumentPage | None:
        return next((p for p in self.documents if p.citation.citation_id == citation_id), None)

    @property
    def present_evidence_ids(self) -> frozenset[str]:
        supplied = {
            cid
            for cid, item in self._by_id.items()
            if item.value_status is EvidenceValueStatus.PRESENT
        }
        pages = {page.citation.citation_id for page in self.documents if page.text}
        return frozenset(supplied | pages)

    @property
    def must_discount(self) -> frozenset[str]:
        """Facts a Low call must explicitly discount: the billing-integrity flags that are set."""
        return frozenset(name.value for name in self.case.baseline.integrity_flags)

    @property
    def allowed_numbers(self) -> frozenset[Decimal]:
        numbers: set[Decimal] = set(_SMALL_COUNTS)
        for item in self.evidence:
            numbers |= numbers_in(str(item.value)) if item.value is not None else set()
            # Labels carry numbers too, e.g. "Prior claims in last 12 months".
            numbers |= numbers_in(item.label)
            spec = FIELD_SPECS[ReferralField(item.citation.citation_id.rsplit(":", 1)[1])]
            # Ratios are often written as percentages (0.72 -> 72%).
            if spec.kind is ValueKind.RATIO and isinstance(item.value, float):
                numbers.add(_normal(Decimal(str(item.value)) * 100))
        for page in self.documents:
            numbers |= numbers_in(page.text or "")
        for signal, context in self.context:
            for value in (
                context.compared_cases,
                context.median,
                context.lower_quartile,
                context.upper_quartile,
                context.cases_lower,
                context.cases_higher,
                context.set_cases,
            ):
                if value is not None:
                    numbers.add(_normal(Decimal(str(value))))
            if FIELD_SPECS[signal].kind is ValueKind.RATIO:
                for share in (context.median, context.lower_quartile, context.upper_quartile):
                    if share is not None:
                        numbers.add(_normal(Decimal(str(share)) * 100))
        return frozenset(numbers)

    def model_input(self) -> dict[str, Any]:
        """The case evidence section of the prompt: facts only, no cutoffs or rule band."""
        baseline = self.case.baseline
        content: dict[str, Any] = {
            "case_id": self.case_id,
            "care_type": self.case.referral.care_type,
            "care_setting": baseline.care_setting.value if baseline.care_setting else None,
            "evidence": [
                {
                    "id": item.citation.citation_id,
                    "field": item.citation.citation_id.rsplit(":", 1)[1],
                    "label": item.label,
                    "value": item.value,
                    "status": item.value_status.value,
                }
                for item in self.evidence
            ],
            "signal_context": [
                {
                    "signal": signal.value,
                    "id": self.case.referral.citation_id(signal),
                    **context.model_dump(mode="json", exclude_none=True),
                }
                for signal, context in self.context
            ],
            "signal_context_note": CONTEXT_NOTE,
            "data_checks": [hold.message for hold in self.case.holds],
            "sources": [
                {"source": s.display_name, "status": s.status.value, "reason": s.reason_code}
                for s in self.sources
            ],
            "playbook_checks": [
                {
                    "check_id": matched.check.check_id,
                    "title": matched.check.title,
                    "record_to_check": matched.check.record_to_check,
                    "less_concerning_if": matched.check.less_concerning_if,
                    "more_concerning_if": matched.check.more_concerning_if,
                    "evidence_ids": list(matched.citation_ids),
                }
                for matched in self.checks
            ],
        }
        if (delta := self.peer_amount_delta) is not None:
            direction = "above" if delta > 0 else "below"
            content["peer_amount_comparison"] = {
                "id": self.case.referral.citation_id(ReferralField.AMOUNT_VS_PEER_AVG_PCT),
                "meaning": (
                    f"{_normal(Decimal(str(delta))):f}% {direction} the peer average"
                    if delta
                    else "Equal to the peer average"
                ),
            }
        # Only eligible pages with text enter a reassessment's evidence.
        if self.documents:
            content["uploaded_documents"] = [
                {
                    "id": page.citation.citation_id,
                    "title": page.citation.label,
                    "provenance": "investigator-supplied, not verified with a source system",
                    "text": page.text,
                }
                for page in self.documents
            ]
        return content


def build_pack(
    case: CaseBaseline,
    sources: tuple[SourceAvailability, ...],
    documents: tuple[DocumentPage, ...] = (),
    *,
    signals: BatchSignals,
    guide: SignalGuide | None = None,
) -> CasePack:
    context = tuple(
        (signal, found)
        for signal in SIGNALS
        if (found := signals.context(case.referral, signal)) is not None
    )
    return CasePack(
        case=case,
        evidence=tuple(evidence_items(case.referral)),
        sources=sources,
        checks=tuple(matching_checks(case)),
        context=context,
        guide=guide,
        documents=tuple(page for page in documents if page.text),
    )


def numbers_in(text: str) -> set[Decimal]:
    found = set()
    for token in NUMBER.findall(text):
        try:
            found.add(_normal(Decimal(token.replace(",", ""))))
        except InvalidOperation:
            continue
    return found


def _normal(value: Decimal) -> Decimal:
    # Signs and trailing zeros do not matter: "+33%" matches 33 and 0.30 matches 0.3.
    return abs(value).normalize()
