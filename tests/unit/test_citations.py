from __future__ import annotations

import pytest
from pydantic import ValidationError

from investigator.contracts.citations import (
    CitationKind,
    CitationRef,
    InvalidCitationIdError,
    case_evidence_citation,
    cites_this_case,
    document_citation,
    investigator_note_citation,
    parse_citation_id,
    public_guidance_citation,
    team_conclusion_citation,
)


@pytest.mark.parametrize(
    ("citation_id", "kind", "case_id", "parts"),
    [
        (
            case_evidence_citation("C1050", "duplicate_service_billed"),
            CitationKind.CASE_EVIDENCE,
            "C1050",
            {"field": "duplicate_service_billed"},
        ),
        (
            document_citation("C1050", "doc-1", 2),
            CitationKind.DOCUMENT,
            "C1050",
            {"document_id": "doc-1", "locator": "p2"},
        ),
        (
            public_guidance_citation("cms-0091.description.p1"),
            CitationKind.PUBLIC_GUIDANCE,
            None,
            {"passage_id": "cms-0091.description.p1"},
        ),
        (
            investigator_note_citation("C1050", "evt_42"),
            CitationKind.INVESTIGATOR_NOTE,
            "C1050",
            {"event_id": "evt_42"},
        ),
        (
            team_conclusion_citation("C1040", "tc_1"),
            CitationKind.TEAM_CONCLUSION,
            "C1040",
            {"conclusion_id": "tc_1"},
        ),
    ],
)
def test_builders_round_trip_through_the_parser(
    citation_id: str, kind: CitationKind, case_id: str | None, parts: dict[str, str]
) -> None:
    parsed = parse_citation_id(citation_id)

    assert parsed.kind is kind
    assert parsed.case_id == case_id
    assert parsed.parts == parts


def test_case_evidence_id_is_deterministic() -> None:
    first = case_evidence_citation("C1050", "duplicate_service_billed")

    assert first == "E:C1050:duplicate_service_billed"
    assert case_evidence_citation("C1050", "duplicate_service_billed") == first


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "X:C1050:field",
        "E:C1050",
        "E:C1050:Field",
        "E:../C1050:field",
        "D:C1050:doc-1",
        "K:",
        "N:C1050:evt 1",
        "E:C1050:field:extra",
    ],
)
def test_malformed_ids_are_rejected(bad_id: str) -> None:
    with pytest.raises(InvalidCitationIdError):
        parse_citation_id(bad_id)


def test_document_pages_start_at_one() -> None:
    with pytest.raises(InvalidCitationIdError):
        document_citation("C1050", "doc-1", 0)


def test_only_supplied_fields_and_documents_count_as_case_evidence() -> None:
    evidence = {kind for kind in CitationKind if kind.is_case_evidence}

    assert evidence == {CitationKind.CASE_EVIDENCE, CitationKind.DOCUMENT}


def test_team_conclusions_and_guidance_never_cite_the_open_case() -> None:
    assert cites_this_case("E:C1050:duplicate_service_billed", "C1050")
    assert not cites_this_case("E:C1001:duplicate_service_billed", "C1050")
    assert not cites_this_case("K:cms-0091", "C1050")
    assert not cites_this_case("P:C1050:tc_1", "C1050")


def test_citation_ref_kind_and_case_must_match_the_id() -> None:
    CitationRef(
        citation_id="E:C1050:x", kind=CitationKind.CASE_EVIDENCE, label="x", case_id="C1050"
    )

    with pytest.raises(ValidationError, match="does not match"):
        CitationRef(citation_id="E:C1050:x", kind=CitationKind.DOCUMENT, label="x", case_id="C1050")
    with pytest.raises(ValidationError, match="case_id must be"):
        CitationRef(citation_id="E:C1050:x", kind=CitationKind.CASE_EVIDENCE, label="x")
