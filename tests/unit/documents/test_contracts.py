from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from investigator.contracts.citations import CitationKind, CitationRef
from investigator.contracts.documents import CaseDocument, DocumentPage


def _document(**overrides: Any) -> dict[str, Any]:
    return {
        "case_id": "C9001",
        "document_id": "doc-1",
        "source_id": "investigator_upload",
        "provenance": "investigator_supplied",
        "category": "invoice",
        "title": "Invoice",
        "file_name": "invoice.pdf",
        "media_type": "application/pdf",
        "size_bytes": 10,
        "sha256": "a" * 64,
        "page_count": 2,
        "pages_with_text": 2,
        "extraction_status": "extracted",
        "mentions_case_claim_number": True,
        "uploaded_by": "Local investigator",
        "uploaded_at": datetime(2026, 1, 1, tzinfo=UTC),
        **overrides,
    }


def _citation(citation_id: str) -> CitationRef:
    return CitationRef(
        citation_id=citation_id, kind=CitationKind.DOCUMENT, label="Invoice", case_id="C9001"
    )


def test_a_valid_document_record() -> None:
    assert CaseDocument.model_validate(_document()).page_count == 2


@pytest.mark.parametrize(
    "overrides",
    [
        {"extraction_status": "partial"},
        {"pages_with_text": 3},
        {"pages_with_text": 0, "extraction_status": "not_extracted"},
        {"document_id": "doc-01"},
        {"page_count": 21},
    ],
)
def test_document_records_must_be_consistent(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        CaseDocument.model_validate(_document(**overrides))


def test_a_page_must_cite_itself_and_carry_text_only_when_extracted() -> None:
    page = {
        "case_id": "C9001",
        "document_id": "doc-1",
        "page_number": 2,
        "text_status": "extracted",
        "text": "SYNTHETIC",
        "truncated": False,
    }
    DocumentPage.model_validate({**page, "citation": _citation("D:C9001:doc-1:p2")})

    for wrong in (
        {"citation": _citation("D:C9001:doc-1:p1")},
        {"citation": _citation("D:C9001:doc-2:p2")},
        {"citation": _citation("D:C9001:doc-1:p2"), "text_status": "no_text"},
    ):
        with pytest.raises(ValidationError):
            DocumentPage.model_validate({**page, **wrong})
