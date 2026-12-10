"""Deterministic, self-describing citation IDs: E (case field), D (document page),
K (public guidance, never case evidence), N (investigator note), P (conclusion on another case)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Self

from pydantic import AfterValidator, StringConstraints, model_validator

from investigator.contracts.common import CASE_ID_PATTERN, CaseId, ContractModel


class CitationKind(StrEnum):
    CASE_EVIDENCE = "E"
    DOCUMENT = "D"
    PUBLIC_GUIDANCE = "K"
    INVESTIGATOR_NOTE = "N"
    TEAM_CONCLUSION = "P"

    @property
    def is_case_evidence(self) -> bool:
        """Only supplied fields and case documents can support a fact about the case."""
        return self in (CitationKind.CASE_EVIDENCE, CitationKind.DOCUMENT)

    @property
    def is_case_bound(self) -> bool:
        """Public guidance is the only kind that is not tied to a case ID."""
        return self is not CitationKind.PUBLIC_GUIDANCE


_CASE = CASE_ID_PATTERN.strip("^$")
# Segments allow only letters, digits, "_" and "-" so IDs are safe in URLs and cannot hold ":".
_SEGMENT = r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}"
_FIELD = r"[a-z][a-z0-9_]{0,63}(?:\.[a-z][a-z0-9_]{0,63}){0,3}"
_LOCATOR = r"[a-z0-9][a-z0-9_.-]{0,31}"
_PASSAGE = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}"

# Formats: E:{case}:{field}, D:{case}:{document}:{locator}, K:{passage},
# N:{case}:{event} and P:{source case}:{conclusion}.
_PATTERNS: dict[CitationKind, re.Pattern[str]] = {
    CitationKind.CASE_EVIDENCE: re.compile(rf"^E:(?P<case_id>{_CASE}):(?P<field>{_FIELD})$"),
    CitationKind.DOCUMENT: re.compile(
        rf"^D:(?P<case_id>{_CASE}):(?P<document_id>{_SEGMENT}):(?P<locator>{_LOCATOR})$"
    ),
    CitationKind.PUBLIC_GUIDANCE: re.compile(rf"^K:(?P<passage_id>{_PASSAGE})$"),
    CitationKind.INVESTIGATOR_NOTE: re.compile(
        rf"^N:(?P<case_id>{_CASE}):(?P<event_id>{_SEGMENT})$"
    ),
    CitationKind.TEAM_CONCLUSION: re.compile(
        rf"^P:(?P<case_id>{_CASE}):(?P<conclusion_id>{_SEGMENT})$"
    ),
}


class InvalidCitationIdError(ValueError):
    """Raised when a string is not a well-formed citation ID."""


@dataclass(frozen=True, slots=True)
class ParsedCitation:
    kind: CitationKind
    case_id: str | None
    parts: dict[str, str]


def parse_citation_id(citation_id: str) -> ParsedCitation:
    prefix = citation_id[:1]
    try:
        kind = CitationKind(prefix)
    except ValueError:
        raise InvalidCitationIdError(f"unknown citation prefix in {citation_id!r}") from None
    match = _PATTERNS[kind].fullmatch(citation_id)
    if match is None:
        raise InvalidCitationIdError(f"malformed {kind.name} citation {citation_id!r}")
    parts = match.groupdict()
    return ParsedCitation(kind=kind, case_id=parts.pop("case_id", None), parts=parts)


def _validate_citation_id(value: str) -> str:
    parse_citation_id(value)
    return value


CitationId = Annotated[
    str,
    StringConstraints(min_length=3, max_length=200),
    AfterValidator(_validate_citation_id),
]


def _build(kind: CitationKind, *segments: str) -> str:
    return _validate_citation_id(":".join((kind.value, *segments)))


def case_evidence_citation(case_id: str, field: str) -> str:
    return _build(CitationKind.CASE_EVIDENCE, case_id, field)


def document_citation(case_id: str, document_id: str, page: int) -> str:
    if page < 1:
        raise InvalidCitationIdError("document pages are numbered from 1")
    return _build(CitationKind.DOCUMENT, case_id, document_id, f"p{page}")


def public_guidance_citation(passage_id: str) -> str:
    return _build(CitationKind.PUBLIC_GUIDANCE, passage_id)


def investigator_note_citation(case_id: str, event_id: str) -> str:
    return _build(CitationKind.INVESTIGATOR_NOTE, case_id, event_id)


def team_conclusion_citation(source_case_id: str, conclusion_id: str) -> str:
    return _build(CitationKind.TEAM_CONCLUSION, source_case_id, conclusion_id)


def cites_this_case(citation_id: str, case_id: str) -> bool:
    """True when a case-bound citation points at ``case_id``. Team conclusions never count:
    they describe another case and only hint at what to check first."""
    parsed = parse_citation_id(citation_id)
    if parsed.kind in (CitationKind.PUBLIC_GUIDANCE, CitationKind.TEAM_CONCLUSION):
        return False
    return parsed.case_id == case_id


class CitationRef(ContractModel):
    """A clickable reference shown next to a statement. The API resolves it to the source."""

    citation_id: CitationId
    kind: CitationKind
    label: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    case_id: CaseId | None = None

    @model_validator(mode="after")
    def _matches_id(self) -> Self:
        parsed = parse_citation_id(self.citation_id)
        if parsed.kind is not self.kind:
            raise ValueError(f"kind {self.kind.value} does not match {self.citation_id!r}")
        if parsed.case_id != self.case_id:
            raise ValueError(f"case_id must be {parsed.case_id!r} for {self.citation_id!r}")
        return self
