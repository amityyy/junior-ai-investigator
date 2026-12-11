"""The signal guide: before any case is assessed, the AI reads facts about the batch and decides
which signals matter, which overlap, what innocently explains each, and how they combine. Code
checks the guide; every case assessment then reads it (design plan section 3)."""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any, Protocol

from openai.lib._pydantic import to_strict_json_schema

from investigator.assessments.evidence_pack import numbers_in
from investigator.assessments.prompt import capped
from investigator.assessments.signal_context import SIGNAL_NAMES, SIGNALS
from investigator.assessments.validation import raw_field_name, states_conclusion
from investigator.contracts.signal_guide import (
    SignalFacts,
    SignalGuideDraft,
    SignalGuideNote,
)
from investigator.referrals.schema import FIELD_SPECS, ReferralField, ValueKind

GUIDE_PROMPT_VERSION = "2026-12-11.2"
MAX_TEXT = 300
MAX_OVERVIEW = 400
MAX_COMBINATIONS = 4
# Counts a guide may write without a fact behind them ("two flags", "ten signals").
_SMALL_NUMBERS = frozenset(Decimal(n) for n in (0, 1, 2, 3, 4, 10))

GUIDE_INSTRUCTIONS = """\
You set up how an insurance special investigations unit reads ten screening signals on referred
long-term care claims, before any case is assessed. An AI then judges each case from your guide,
the case's own values and where each value sits among referred cases of the same care setting.

SIGNAL FACTS are computed by code from this referral file: for each care setting (adult_day is
adult day care; in_home is home health aide and in-home care; residential is assisted living and
skilled nursing), how each number spreads (count, minimum, quartiles, median, maximum) and how
often each flag is set; how strongly each pair of signals moves together across all cases
(Pearson correlation, flags as 0 or 1); and how many cases set both billing-integrity flags, all
four flags, or none. These are referred cases only, with no confirmed outcomes. They describe the
queue, not what fraud looks like, and cannot show that any signal predicts fraud.

What each signal records:
- duplicate_service_billed: the original system thinks the same service may have been billed
  more than once. A correction, void or resubmission can look the same.
- service_overlap_other_provider: another provider billed for the same member on overlapping
  dates.
- weekly_visit_frequency: billed visits per week.
- member_provider_distance_miles: distance between the member's and the provider's addresses on
  file; the provider address may be an office.
- weekend_billing_ratio: share of billed service on weekends.
- amount_vs_peer_avg_pct: signed percent difference from a peer average the original system
  computed; we do not know how it defines peers.
- round_dollar_billing_ratio: share of billed amounts that are round dollar figures.
- shared_contact_with_provider: the member and provider share contact details.
- recent_policy_change_flag: the member's policy changed recently.
- prior_claims_last_12mo: the member's claims in the last 12 months.
Care type, state and claim amount are context, not signals.

Care settings: adult_day is adult day care, where the member travels to a center that is
usually open on weekdays; in_home is home health aide and in-home care, where staff travel to
the member's home; residential is assisted living and skilled nursing, where the member lives
at the facility.

Decide, for this batch:
- signals: exactly one entry for each of the ten signals.
  - role: primary (can drive a call on its own or with one other signal), supporting (adds
    weight to a concern another signal raises), or context_only (explains or qualifies other
    signals and never raises priority by itself).
  - why: why this role, from what the signal records and what the facts show.
  - where_it_matters: the care settings where it matters more or less, and why, from how care
    is delivered there. If a signal carries no information in a setting, say so plainly.
  - innocent_explanations: the most common legitimate reasons for a high value or a set flag.
  - more_concerning_when: what would make it more concerning, in terms of other signals or
    records, not a fixed number.
  - overlaps_with: signals that largely record the same underlying event in this batch, so a
    case should not count them as independent evidence. Strong correlation alone is not the
    same as recording the same event; say which you judged to overlap and why in "why".
- combinations: one to four combinations and how to read them together: which make a stronger
  concern than any part alone, and which look alarming together but share one innocent
  explanation.
- overview: two or three sentences on how to weigh the signals in this batch.

Rules:
- Do not set numeric cutoffs or say that a value above some number is concerning. Describe
  position relative to same-setting cases instead (for example "among the highest in its care
  setting"); each case assessment compares its values with its care setting.
- Use only numbers that appear in SIGNAL FACTS. Write in plain words and describe a signal by
  what it means (for example "weekend billing"), never by its field name; field names belong
  only in the signal, overlaps_with and signals lists.
- Never say fraud happened, guess intent or recommend denying claims. Payment, policy and
  investigation records are not connected.
- INVESTIGATOR NOTES are investigators' views on the previous guide. Weigh each one; follow it
  when it fits the facts and say so in that signal's "why". They are judgment, not evidence.
- Keep every text field under 300 characters and the overview under 400.
"""


class SignalGuideModel(Protocol):
    @property
    def name(self) -> str: ...

    def guide(self, request: GuideRequest) -> SignalGuideDraft:
        """One structured guide, or raise ModelCallError."""
        ...


@dataclass(frozen=True, slots=True)
class GuideRequest:
    instructions: str
    facts: str
    notes: str
    feedback: tuple[str, ...] = ()


def build_guide_request(facts: SignalFacts, notes: Sequence[SignalGuideNote]) -> GuideRequest:
    shown = [
        {"signal": note.signal, "note": note.text, "on_guide": note.guide_id} for note in notes
    ]
    return GuideRequest(
        instructions=GUIDE_INSTRUCTIONS,
        facts=_json(facts.model_dump(mode="json")),
        notes=_json({"notes": shown}) if shown else "No investigator notes yet.",
    )


def with_guide_feedback(request: GuideRequest, problems: Sequence[str]) -> GuideRequest:
    return replace(request, feedback=capped(problems))


_BASE: dict[str, Any] = to_strict_json_schema(SignalGuideDraft)


def guide_schema() -> dict[str, Any]:
    """The strict schema with every signal name an enum of the ten signals."""
    schema = copy.deepcopy(_BASE)
    defs = schema["$defs"]
    names = {"type": "string", "enum": [signal.value for signal in SIGNALS]}
    defs["GuideSignalDraft"]["properties"]["signal"] = names
    defs["GuideSignalDraft"]["properties"]["overlaps_with"]["items"] = names
    defs["GuideCombinationDraft"]["properties"]["signals"]["items"] = names
    return schema


def check_guide(draft: SignalGuideDraft, facts: SignalFacts) -> list[str]:
    """Every reason the guide cannot be used; empty when it may be shown and read by triage."""
    problems: list[str] = []
    seen = [entry.signal for entry in draft.signals]
    missing = sorted(SIGNAL_NAMES - set(seen))
    if missing:
        problems.append(f"signals is missing {', '.join(missing)}")
    repeated = sorted({name for name in seen if seen.count(name) > 1})
    if repeated:
        problems.append(f"signals lists {', '.join(repeated)} more than once")
    for name in sorted(set(seen) - SIGNAL_NAMES):
        problems.append(f"signals names an unknown signal {name!r}")
    if not any(entry.role.value == "primary" for entry in draft.signals):
        problems.append("at least one signal must be primary")
    for entry in draft.signals:
        for other in entry.overlaps_with:
            if other == entry.signal:
                problems.append(f"{entry.signal} cannot overlap with itself")
            elif other not in SIGNAL_NAMES:
                problems.append(f"{entry.signal} overlaps with an unknown signal {other!r}")
    if not 1 <= len(draft.combinations) <= MAX_COMBINATIONS:
        problems.append(f"combinations must have 1 to {MAX_COMBINATIONS} items")
    for i, combination in enumerate(draft.combinations):
        if len(set(combination.signals)) < 2:
            problems.append(f"combinations[{i}] must name at least two different signals")
    allowed = _allowed_numbers(facts)
    for name, text, limit in _texts(draft):
        if not text.strip():
            problems.append(f"{name} is empty")
        elif len(text) > limit:
            problems.append(f"{name} is longer than {limit} characters")
        invented = sorted(str(n) for n in numbers_in(text) - allowed)
        if invented:
            problems.append(f"{name} uses numbers not in the facts: {', '.join(invented)}")
        if states_conclusion(text):
            problems.append(f"{name} states a conclusion the AI may not draw")
        if field := raw_field_name(text):
            problems.append(f"{name} uses the field name {field}; describe it in words")
    return problems


def make_guide_id(draft: SignalGuideDraft, facts: SignalFacts, model: str) -> str:
    basis = {
        "draft": draft.model_dump(mode="json"),
        "facts": facts.model_dump(mode="json"),
        "model": model,
        "prompt_version": GUIDE_PROMPT_VERSION,
    }
    digest = hashlib.sha256(_json(basis).encode("utf-8")).hexdigest()
    return f"guide_{digest[:12]}"


def _allowed_numbers(facts: SignalFacts) -> frozenset[Decimal]:
    numbers: set[Decimal] = set(_SMALL_NUMBERS)

    def add(value: float | int | None, *, percent: bool = False) -> None:
        if value is None:
            return
        number = abs(Decimal(str(value))).normalize()
        numbers.add(number)
        if percent:
            numbers.add((number * 100).normalize())

    add(facts.case_count)
    add(facts.both_integrity_flags)
    add(facts.all_four_flags)
    add(facts.no_flags)
    for spread in facts.spreads:
        ratio = FIELD_SPECS[ReferralField(spread.signal)].kind is ValueKind.RATIO
        add(spread.case_count)
        for value in (
            spread.minimum,
            spread.lower_quartile,
            spread.median,
            spread.upper_quartile,
            spread.maximum,
        ):
            add(value, percent=ratio)
    for rate in facts.flag_rates:
        add(rate.set_count)
        add(rate.case_count)
    for pair in facts.pairs:
        add(pair.correlation, percent=True)
    return frozenset(numbers)


def _texts(draft: SignalGuideDraft) -> list[tuple[str, str, int]]:
    texts = [("overview", draft.overview, MAX_OVERVIEW)]
    for entry in draft.signals:
        texts += [
            (f"{entry.signal}.why", entry.why, MAX_TEXT),
            (f"{entry.signal}.where_it_matters", entry.where_it_matters, MAX_TEXT),
            (f"{entry.signal}.innocent_explanations", entry.innocent_explanations, MAX_TEXT),
            (f"{entry.signal}.more_concerning_when", entry.more_concerning_when, MAX_TEXT),
        ]
    texts += [
        (f"combinations[{i}].reading", c.reading, MAX_TEXT)
        for i, c in enumerate(draft.combinations)
    ]
    return texts


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=1)
