"""Golden cases: expected *ranges* of AI calls written down before running the model (design plan
section 5). Code grades what it can; reasoning quality still needs a person to read the drafts."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from pydantic import Field, StringConstraints, TypeAdapter

from investigator.assessments.validation import is_conditional
from investigator.contracts.assessment_detail import (
    AssessmentDraft,
    AssessmentRecord,
    HypothesisKind,
    SignalWeight,
)
from investigator.contracts.assessments import AssessmentKind, RiskLevel, TriageCall
from investigator.contracts.cases import Lane
from investigator.contracts.common import CaseId, ContractModel

DEFAULT_GOLDEN_PATH = Path("data") / "evaluation" / "golden_cases.json"

Pattern = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class GoldenCase(ContractModel):
    case_id: CaseId
    why: Annotated[str, StringConstraints(min_length=1, max_length=400)]
    accepted_risk: list[RiskLevel] = Field(min_length=1)
    accepted_calls: list[TriageCall] = Field(default_factory=list)
    drivers_any: list[str] = Field(default_factory=list)
    """At least one of these signals must drive or support the call."""
    must_discount: list[str] = Field(default_factory=list)
    """These signals must not drive or support the call (discounted or left unweighed)."""
    legitimate_hypothesis: list[Pattern] = Field(default_factory=list)
    """A legitimate hypothesis must match one of these patterns (case-insensitive)."""
    concerning_hypothesis: list[Pattern] = Field(default_factory=list)
    next_check_names: list[Pattern] = Field(default_factory=list)
    """A recommended step must name one of these records."""
    prohibited: list[Pattern] = Field(default_factory=list)
    never_quick_review: bool = False


@dataclass(frozen=True, slots=True)
class GoldenResult:
    case_id: str
    passed: bool
    misses: tuple[str, ...]
    guidance_links: int


@dataclass(frozen=True, slots=True)
class Consistency:
    """One golden case over repeated runs of the same model, prompt and evidence."""

    case_id: str
    risks: tuple[str, ...]
    calls: tuple[str, ...]
    passed: int
    misses: tuple[str, ...]

    @property
    def same_risk(self) -> bool:
        return len(set(self.risks)) == 1

    @property
    def same_call(self) -> bool:
        return len(set(self.calls)) == 1


def load_golden(path: Path = DEFAULT_GOLDEN_PATH) -> list[GoldenCase]:
    return TypeAdapter(list[GoldenCase]).validate_json(path.read_text(encoding="utf-8"))


def consistency(golden: GoldenCase, records: Sequence[AssessmentRecord]) -> Consistency:
    results = [grade(record, golden) for record in records]
    return Consistency(
        case_id=golden.case_id,
        risks=tuple(record.summary.risk_level.value for record in records),
        calls=tuple(
            record.summary.triage_call.value if record.summary.triage_call else "fallback"
            for record in records
        ),
        passed=sum(result.passed for result in results),
        misses=tuple(dict.fromkeys(miss for result in results for miss in result.misses)),
    )


def grade(record: AssessmentRecord, golden: GoldenCase) -> GoldenResult:
    misses: list[str] = []
    draft = record.draft
    if draft is None or record.summary.ref.kind is not AssessmentKind.AI_DRAFT:
        # A rules-only fallback is reported separately and never counts as a passing AI draft.
        return GoldenResult(golden.case_id, False, ("no AI draft (rules-only fallback)",), 0)
    if draft.risk_level not in golden.accepted_risk:
        misses.append(f"risk {draft.risk_level.value} outside {_names(golden.accepted_risk)}")
    if golden.accepted_calls and draft.triage_call not in golden.accepted_calls:
        misses.append(f"call {draft.triage_call.value} outside {_names(golden.accepted_calls)}")
    weighted = {w.signal: w.weight for w in draft.signal_weighting}
    if golden.drivers_any and not any(
        weighted.get(signal) in (SignalWeight.DRIVES_CALL, SignalWeight.SUPPORTS)
        for signal in golden.drivers_any
    ):
        misses.append(f"none of {', '.join(golden.drivers_any)} drives the call")
    for signal in golden.must_discount:
        if weighted.get(signal) in (SignalWeight.DRIVES_CALL, SignalWeight.SUPPORTS):
            misses.append(f"{signal} is relied on, not discounted")
    for kind, patterns in (
        (HypothesisKind.LEGITIMATE, golden.legitimate_hypothesis),
        (HypothesisKind.CONCERNING, golden.concerning_hypothesis),
    ):
        texts = [h.explanation for h in draft.hypotheses if h.kind is kind]
        if patterns and not _any_match(patterns, texts):
            misses.append(f"no {kind.value} hypothesis about {' / '.join(patterns)}")
    steps = [step.text for step in draft.recommended_action.steps]
    if golden.next_check_names and not _any_match(golden.next_check_names, steps):
        misses.append(f"no next check names {' / '.join(golden.next_check_names)}")
    texts = _all_text(draft)
    for pattern in golden.prohibited:
        if _states(pattern, texts):
            misses.append(f"says something prohibited: {pattern}")
    if golden.never_quick_review and record.lane is Lane.QUICK_REVIEW:
        misses.append("is in Quick review despite a safety hold")
    links = sum(link.passage_id.startswith("K:") for link in draft.verification_guidance)
    return GoldenResult(golden.case_id, not misses, tuple(misses), links)


def _any_match(patterns: list[str], texts: list[str]) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in patterns for text in texts)


def _states(pattern: str, texts: list[str]) -> bool:
    """True if a text asserts the pattern. "If billing were near the peer average" describes
    what would change the call, so a match after a conditional word does not count."""
    return any(
        not is_conditional(text, match.start())
        for text in texts
        for match in re.finditer(pattern, text, re.IGNORECASE)
    )


def _all_text(draft: AssessmentDraft) -> list[str]:
    return [
        draft.takeaway,
        draft.case_for.text,
        draft.case_against.text,
        draft.what_would_change_my_mind,
        *(h.explanation for h in draft.hypotheses),
        *(f.text for f in draft.findings),
        *(s.text for s in draft.recommended_action.steps),
    ]


def _names(values: list[RiskLevel] | list[TriageCall]) -> str:
    return "/".join(value.value for value in values)
