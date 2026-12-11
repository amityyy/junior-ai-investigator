"""How the AI reads the ten screening signals for a batch: facts computed in code (how values
spread among referred cases in each care setting, how often flags are set, which signals move
together) and the AI-written signal guide built from them. No cutoff or level appears here."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, StringConstraints

from investigator.contracts.common import CareSetting, ContractModel

ShortText = Annotated[str, StringConstraints(min_length=1, max_length=300)]
NoteText = Annotated[str, StringConstraints(min_length=3, max_length=1000)]
SignalName = Annotated[str, StringConstraints(min_length=1, max_length=64)]
GuideId = Annotated[str, StringConstraints(pattern=r"^guide_[0-9a-f]{12}$")]


class SignalRole(StrEnum):
    """What a signal can do in a call, decided by the AI for this batch."""

    PRIMARY = "primary"
    """Can drive a call, on its own or with one other signal."""
    SUPPORTING = "supporting"
    """Adds weight to a concern another signal raises; does not drive a call alone."""
    CONTEXT_ONLY = "context_only"
    """Explains or qualifies other signals; never raises priority by itself."""


# Model-facing parts: plain strings and lists so the schema works with strict structured
# outputs. assessments/signal_guide.py checks names, lengths and numbers afterwards.
class GuideSignalDraft(ContractModel):
    signal: str
    role: SignalRole
    why: str
    where_it_matters: str
    innocent_explanations: str
    more_concerning_when: str
    overlaps_with: list[str]


class GuideCombinationDraft(ContractModel):
    signals: list[str]
    reading: str


class SignalGuideDraft(ContractModel):
    """Exactly what the model returns: one entry per signal, then how they combine."""

    overview: str
    signals: list[GuideSignalDraft]
    combinations: list[GuideCombinationDraft]


class SettingSpread(ContractModel):
    """How one number spreads among the referred cases of one care setting."""

    care_setting: CareSetting
    signal: SignalName
    case_count: Annotated[int, Field(ge=0)]
    minimum: float | None
    lower_quartile: float | None
    median: float | None
    upper_quartile: float | None
    maximum: float | None


class SettingFlagRate(ContractModel):
    care_setting: CareSetting
    signal: SignalName
    set_count: Annotated[int, Field(ge=0)]
    case_count: Annotated[int, Field(ge=0)]


class SignalPair(ContractModel):
    """Pearson correlation across every referred case with both values (flags as 0 or 1)."""

    first: SignalName
    second: SignalName
    correlation: float


class SignalFacts(ContractModel):
    """Computed in code from the referral file. These are referred cases only, with no
    confirmed outcomes, so they describe the queue, not what fraud looks like."""

    case_count: Annotated[int, Field(ge=0)]
    spreads: list[SettingSpread]
    flag_rates: list[SettingFlagRate]
    pairs: list[SignalPair]
    both_integrity_flags: Annotated[int, Field(ge=0)]
    all_four_flags: Annotated[int, Field(ge=0)]
    no_flags: Annotated[int, Field(ge=0)]


class SignalGuide(ContractModel):
    """The checked guide every case assessment in a batch reads."""

    guide_id: GuideId
    draft: SignalGuideDraft
    facts: SignalFacts
    model: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    prompt_version: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    generated_at: AwareDatetime
    notes_considered: Annotated[int, Field(ge=0)]
    """Investigator notes on the previous guide that the model read before writing this one."""


class SignalContext(ContractModel):
    """Where one case's value sits among referred cases of the same care setting. Facts only:
    the AI decides whether that is unusual or matters."""

    kind: Literal["number", "flag"]
    care_setting: CareSetting | None
    compared_cases: Annotated[int, Field(ge=0)]
    """Same-setting cases with a usable value, this case included."""
    median: float | None
    lower_quartile: float | None = None
    upper_quartile: float | None = None
    """The middle half of same-setting values lies between the two quartiles."""
    cases_lower: Annotated[int, Field(ge=0)] | None
    cases_higher: Annotated[int, Field(ge=0)] | None
    set_cases: Annotated[int, Field(ge=0)] | None
    """For a flag: same-setting cases where it is set, this case included."""


class SignalGuideNote(ContractModel):
    """An investigator's view on the guide. It is their judgment, never case evidence; the next
    guide reads it before it is written."""

    note_number: Annotated[int, Field(gt=0)]
    guide_id: GuideId
    signal: SignalName | None
    text: NoteText
    author: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    created_at: AwareDatetime


class SignalGuideNoteRequest(ContractModel):
    guide_id: GuideId
    """The guide on screen; a note on an older guide is refused."""
    signal: SignalName | None = None
    text: NoteText


class SignalGuideRead(ContractModel):
    """The loaded batch's guide and every note on it. ``guide`` is None for a batch made
    before guides existed or from fixtures."""

    guide: SignalGuide | None
    notes: list[SignalGuideNote]
