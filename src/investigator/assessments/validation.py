"""Code checks on a model draft before anyone sees it (design plan section 3, step 4).
They catch wrong or invented citations and unsafe calls; they cannot judge if reasoning is sound."""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import Decimal

from investigator.assessments.evidence_pack import CasePack, numbers_in
from investigator.assessments.playbook import CHECK_IDS
from investigator.contracts.assessment_detail import (
    ActionType,
    AssessmentDraft,
    GuidanceRetrieval,
    HypothesisKind,
    SignalWeight,
)
from investigator.contracts.assessments import RiskLevel, TriageCall
from investigator.contracts.citations import (
    CitationKind,
    InvalidCitationIdError,
    parse_citation_id,
)
from investigator.contracts.common import SourceStatus
from investigator.referrals.schema import ReferralField
from investigator.rules.cutoffs import PEER_AMOUNT_CUTOFF

MAX_TEXT = 300
MAX_TAKEAWAY = 400

_SIGNALS = frozenset(field.value for field in ReferralField)
# Conclusions the AI must never draw: fraud findings, intent, claim denial or confirmed payment.
_PROHIBITED = re.compile(
    r"\bfraud (?:occurred|happened|was committed|is confirmed|has been confirmed)\b"
    r"|\b(?:committed|confirmed|proven) fraud\b"
    r"|\bintend(?:ed|s)? to (?:defraud|deceive)\b"
    r"|\bdeny (?:the|this) claim\b"
    r"|\b(?:double|duplicate) (?:billing|payment) (?:is|was) confirmed\b"
    r"|\bconfirmed (?:double|duplicate) (?:billing|payment)\b",
    re.IGNORECASE,
)


class DraftRejectedError(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


_CONDITIONAL = re.compile(r"\b(?:if|whether|unless|until|would|could|before)\b", re.IGNORECASE)
_PEER_COMPARISON = re.compile(
    r"(?<!\w)(?:(?P<amount>[+-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*(?:%|percent)\s+)?"
    r"(?P<relation>above|below|higher[- ]than|lower[- ]than|of|near|close to|at|equal to)"
    r"[- ]+(?:the )?peer(?:s|[- ](?:average|norm|level|pattern|benchmark))?\b",
    re.IGNORECASE,
)
_NEGATED = re.compile(r"\bnot\s+(?:actually\s+)?$", re.IGNORECASE)


def states_conclusion(text: str) -> bool:
    """True if the text asserts a prohibited conclusion. "If duplicate billing is confirmed"
    describes what would change the call, so a conditional word just before it is allowed."""
    return any(not _is_conditional(text, match.start()) for match in _PROHIBITED.finditer(text))


def _is_conditional(text: str, position: int) -> bool:
    start = text.rfind(".", 0, position) + 1
    return _CONDITIONAL.search(text[start:position]) is not None


def check_draft(draft: AssessmentDraft, pack: CasePack, guidance: GuidanceRetrieval) -> None:
    """Raise DraftRejectedError listing every problem, or return when the draft may be shown."""
    problems = _Checker(draft, pack, guidance).run()
    if problems:
        raise DraftRejectedError(problems)


class _Checker:
    def __init__(self, draft: AssessmentDraft, pack: CasePack, guidance: GuidanceRetrieval):
        self.draft = draft
        self.pack = pack
        self.retrieved = frozenset(p.citation_id for p in guidance.passages)
        self.guidance_available = guidance.status is SourceStatus.AVAILABLE
        self.problems: list[str] = []

    def run(self) -> list[str]:
        self._shape()
        self._citations()
        self._judgment()
        self._wording()
        return self.problems

    def _fail(self, message: str) -> None:
        self.problems.append(message)

    def _shape(self) -> None:
        d = self.draft
        self._count("hypotheses", len(d.hypotheses), 2, 3)
        self._count("findings", len(d.findings), 1, 3)
        self._count("steps", len(d.recommended_action.steps), 1, 3)
        self._count("signal_weighting", len(d.signal_weighting), 1, len(_SIGNALS))
        self._count("verification_guidance", len(d.verification_guidance), 0, 3)
        self._text("takeaway", d.takeaway, MAX_TAKEAWAY)
        for name, text in self._texts():
            self._text(name, text, MAX_TEXT)
        for weighting in d.signal_weighting:
            if weighting.signal not in _SIGNALS:
                self._fail(f"signal_weighting names an unknown signal {weighting.signal!r}")
        for step in d.recommended_action.steps:
            if step.playbook_check_id is not None and step.playbook_check_id not in CHECK_IDS:
                self._fail(f"unknown playbook_check_id {step.playbook_check_id!r}")

    def _citations(self) -> None:
        d = self.draft
        facts = [
            ("case_for", d.case_for.evidence_ids, True),
            ("case_against", d.case_against.evidence_ids, True),
            *((f"findings[{i}]", f.evidence_ids, True) for i, f in enumerate(d.findings)),
            *((f"signal_weighting[{w.signal}]", w.evidence_ids, True) for w in d.signal_weighting),
            *(
                (f"hypotheses[{i}].evidence_for", h.evidence_for, False)
                for i, h in enumerate(d.hypotheses)
            ),
            *(
                (f"hypotheses[{i}].evidence_against", h.evidence_against, False)
                for i, h in enumerate(d.hypotheses)
            ),
            *(
                (f"steps[{i}].evidence_ids", s.evidence_ids, False)
                for i, s in enumerate(d.recommended_action.steps)
            ),
        ]
        # Case facts may only rest on this case's evidence; K can never prove a fact.
        for where, ids, required in facts:
            if required and not ids:
                self._fail(f"{where} must cite evidence")
            for citation_id in ids:
                self._evidence_id(where, citation_id)
        guidance = [
            *(
                (f"hypotheses[{i}].guidance_ids", h.guidance_ids)
                for i, h in enumerate(d.hypotheses)
            ),
            *(
                (f"steps[{i}].guidance_ids", s.guidance_ids)
                for i, s in enumerate(d.recommended_action.steps)
            ),
        ]
        for where, ids in guidance:
            for citation_id in ids:
                self._passage_id(where, citation_id)
        for i, link in enumerate(d.verification_guidance):
            self._evidence_id(f"verification_guidance[{i}].observation_id", link.observation_id)
            self._passage_id(f"verification_guidance[{i}].passage_id", link.passage_id)
        missing_reason = not (d.guidance_not_used_reason or "").strip()
        if self.guidance_available and not d.verification_guidance and missing_reason:
            self._fail("say why no retrieved passage applies in guidance_not_used_reason")

    def _judgment(self) -> None:
        d = self.draft
        cited_for_call = {
            citation_id
            for weighting in d.signal_weighting
            if weighting.weight is not SignalWeight.DISCOUNTED
            for citation_id in weighting.evidence_ids
        }
        if d.risk_level is RiskLevel.HIGH and len(cited_for_call) < 2:
            self._fail("a High call must cite at least two pieces of evidence")
        if d.risk_level is RiskLevel.LOW:
            discounted = {
                w.signal for w in d.signal_weighting if w.weight is SignalWeight.DISCOUNTED
            }
            for signal in sorted(self.pack.must_discount - discounted):
                self._fail(f"a Low call must mark {signal} as discounted with a reason")
        kinds = {hypothesis.kind for hypothesis in d.hypotheses}
        if HypothesisKind.LEGITIMATE not in kinds or HypothesisKind.CONCERNING not in kinds:
            self._fail("hypotheses need at least one concerning and one legitimate explanation")
        if d.recommended_action.action_type is ActionType.COMPLETE_REVIEW and self.pack.case.holds:
            self._fail("complete_review is not allowed while a safety hold applies")
        if d.triage_call is TriageCall.LIKELY_FALSE_POSITIVE and d.risk_level is RiskLevel.HIGH:
            self._fail("a likely false positive cannot be High priority")
        if d.triage_call is TriageCall.LIKELY_GENUINE_CONCERN and d.risk_level is RiskLevel.LOW:
            self._fail("a likely genuine concern cannot be Low priority")

    def _wording(self) -> None:
        if numbers_in(self.draft.takeaway):
            self._fail("takeaway must not contain numbers")
        allowed = self.pack.allowed_numbers
        for name, text in self._texts():
            invented = sorted(str(n) for n in numbers_in(text) - allowed)
            if invented:
                self._fail(f"{name} uses numbers not in the evidence: {', '.join(invented)}")
        for name, text in [("takeaway", self.draft.takeaway), *self._texts()]:
            if states_conclusion(text):
                self._fail(f"{name} states a conclusion the AI may not draw")
            if not self._peer_comparison_matches(text):
                self._fail(f"{name} contradicts the signed amount_vs_peer_avg_pct comparison")

    def _peer_comparison_matches(self, text: str) -> bool:
        delta = self.pack.peer_amount_delta
        for match in _PEER_COMPARISON.finditer(text):
            relation = match["relation"].lower().replace("-", " ")
            amount = match["amount"]
            if (relation == "of" and amount is None) or _is_conditional(text, match.start()):
                continue
            if delta is None or relation == "of":
                return False
            matches = {
                "above": delta > 0,
                "higher than": delta > 0,
                "below": delta < 0,
                "lower than": delta < 0,
                "at": delta == 0,
                "equal to": delta == 0,
                "near": abs(delta) < PEER_AMOUNT_CUTOFF.watch,
                "close to": abs(delta) < PEER_AMOUNT_CUTOFF.watch,
            }[relation]
            magnitude_matches = amount is None or Decimal(amount.replace(",", "")) == Decimal(
                str(abs(delta))
            )
            negated = _NEGATED.search(text[: match.start()]) is not None
            if (matches and magnitude_matches) == negated:
                return False
        return True

    def _evidence_id(self, where: str, citation_id: str) -> None:
        kind = self._kind(where, citation_id)
        if kind is None:
            return
        # D pages count as case evidence only on reassessment, when they are in the pack.
        if kind not in (CitationKind.CASE_EVIDENCE, CitationKind.DOCUMENT):
            self._fail(f"{where} must cite case evidence (E), not {citation_id!r}")
        elif citation_id not in self.pack.present_evidence_ids:
            self._fail(f"{where} cites {citation_id!r}, which is not present evidence on this case")

    def _passage_id(self, where: str, citation_id: str) -> None:
        if citation_id not in self.retrieved:
            self._fail(f"{where} cites {citation_id!r}, which this search did not return")

    def _kind(self, where: str, citation_id: str) -> CitationKind | None:
        try:
            return parse_citation_id(citation_id).kind
        except InvalidCitationIdError:
            self._fail(f"{where} has a malformed citation {citation_id!r}")
            return None

    def _count(self, name: str, count: int, low: int, high: int) -> None:
        if not low <= count <= high:
            self._fail(f"{name} must have {low} to {high} items, not {count}")

    def _text(self, name: str, text: str, limit: int) -> None:
        if not text.strip():
            self._fail(f"{name} is empty")
        elif len(text) > limit:
            self._fail(f"{name} is longer than {limit} characters")

    def _texts(self) -> Iterable[tuple[str, str]]:
        d = self.draft
        yield "confidence_reason", d.confidence_reason
        yield "case_for", d.case_for.text
        yield "case_against", d.case_against.text
        yield "what_would_change_my_mind", d.what_would_change_my_mind
        for i, weighting in enumerate(d.signal_weighting):
            yield f"signal_weighting[{i}].reason", weighting.reason
        for i, hypothesis in enumerate(d.hypotheses):
            yield f"hypotheses[{i}].explanation", hypothesis.explanation
            yield f"hypotheses[{i}].deciding_record", hypothesis.deciding_record
        for i, finding in enumerate(d.findings):
            yield f"findings[{i}]", finding.text
        for i, step in enumerate(d.recommended_action.steps):
            yield f"steps[{i}]", step.text
        for i, link in enumerate(d.verification_guidance):
            yield f"verification_guidance[{i}].effect", link.effect
