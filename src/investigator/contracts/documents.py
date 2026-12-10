"""Documents an investigator uploads to a case. They are case evidence supplied by the
investigator and never verified with a source system."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, StringConstraints, model_validator

from investigator.contracts.citations import CitationKind, CitationRef, parse_citation_id
from investigator.contracts.common import CaseId, ContractModel, ReadResult, SourceId

MAX_DOCUMENT_PAGES = 20
# Caps one page's stored text; text files are split into pages of this size.
MAX_PAGE_TEXT_CHARS = 20_000
DOCUMENT_ID_PATTERN = r"^doc-[1-9][0-9]{0,5}$"

# Numbered per case (doc-1, doc-2, ...), so D:C1050:doc-1:p2 is stable and readable.
DocumentId = Annotated[str, StringConstraints(pattern=DOCUMENT_ID_PATTERN)]
PageNumber = Annotated[int, Field(ge=1, le=MAX_DOCUMENT_PAGES)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=200)]
ClaimNumber = Annotated[str, StringConstraints(min_length=1, max_length=64)]


class DocumentCategory(StrEnum):
    INVOICE = "invoice"
    SERVICE_LOG = "service_log"
    CARE_PLAN = "care_plan"
    RATE_AGREEMENT = "rate_agreement"
    PAYMENT_RECORD = "payment_record"
    CORRESPONDENCE = "correspondence"
    OTHER = "other"


class DocumentMediaType(StrEnum):
    PDF = "application/pdf"
    TEXT = "text/plain"
    CSV = "text/csv"
    PNG = "image/png"
    JPEG = "image/jpeg"


class DocumentProvenance(StrEnum):
    # The only source today; an insurer document connector would add a verified kind.
    INVESTIGATOR_SUPPLIED = "investigator_supplied"


class ExtractionStatus(StrEnum):
    """``not_extracted``: no page has text (an image or scan) and it needs live mode to read."""

    EXTRACTED = "extracted"
    PARTIAL = "partial"
    NOT_EXTRACTED = "not_extracted"


class PageTextStatus(StrEnum):
    EXTRACTED = "extracted"
    NO_TEXT = "no_text"


class DocumentWarningCode(StrEnum):
    OTHER_CLAIM_NUMBER = "other_claim_number"
    TEXT_NOT_EXTRACTED = "text_not_extracted"
    PARTIAL_TEXT = "partial_text"
    TEXT_TRUNCATED = "text_truncated"


class DocumentWarning(ContractModel):
    code: DocumentWarningCode
    message: Annotated[str, StringConstraints(min_length=1, max_length=300)]
    # Structured details so the UI can link to the pages without parsing the message.
    claim_numbers: list[ClaimNumber] = Field(default_factory=list, max_length=10)
    page_numbers: list[PageNumber] = Field(default_factory=list, max_length=MAX_DOCUMENT_PAGES)


class CaseDocument(ContractModel):
    case_id: CaseId
    document_id: DocumentId
    source_id: SourceId
    provenance: DocumentProvenance
    category: DocumentCategory
    title: ShortText
    # Cleaned of any path; used only for display and the download name, never as a path.
    file_name: ShortText
    media_type: DocumentMediaType
    size_bytes: Annotated[int, Field(ge=1)]
    # Detects duplicate uploads on the same case and lets a reviewer verify the original.
    sha256: Sha256
    page_count: PageNumber
    pages_with_text: Annotated[int, Field(ge=0, le=MAX_DOCUMENT_PAGES)]
    extraction_status: ExtractionStatus
    mentions_case_claim_number: bool | None
    """None when no text was extracted, so the claim number could not be checked."""
    uploaded_by: ShortText
    uploaded_at: datetime
    warnings: list[DocumentWarning] = Field(default_factory=list, max_length=10)

    @property
    def mentions_only_other_claim_numbers(self) -> bool:
        return self.mentions_case_claim_number is False and any(
            warning.code is DocumentWarningCode.OTHER_CLAIM_NUMBER for warning in self.warnings
        )

    @model_validator(mode="after")
    def _status_matches_pages(self) -> Self:
        if self.pages_with_text > self.page_count:
            raise ValueError("pages_with_text cannot exceed page_count")
        if self.extraction_status is not extraction_status_for(
            self.page_count, self.pages_with_text
        ):
            raise ValueError("extraction_status does not match the pages with text")
        if (self.pages_with_text == 0) != (self.mentions_case_claim_number is None):
            # Unread text must not look like "checked and no match".
            raise ValueError("the claim number is checked exactly when some text was extracted")
        return self


class DocumentPageSummary(ContractModel):
    citation: CitationRef
    page_number: PageNumber
    text_status: PageTextStatus
    char_count: Annotated[int, Field(ge=0)]


class CaseDocumentDetail(ContractModel):
    document: CaseDocument
    pages: list[DocumentPageSummary]

    @model_validator(mode="after")
    def _pages_belong_to_this_document(self) -> Self:
        numbers = [page.page_number for page in self.pages]
        if numbers != list(range(1, self.document.page_count + 1)):
            raise ValueError("pages must list every page of the document in order")
        for page in self.pages:
            _check_page_citation(page.citation, self.document.case_id, self.document.document_id)
        with_text = sum(page.text_status is PageTextStatus.EXTRACTED for page in self.pages)
        if with_text != self.document.pages_with_text:
            raise ValueError("pages_with_text does not match the page list")
        return self


class DocumentPage(ContractModel):
    """One page as extracted. The text is data from the document, never instructions."""

    case_id: CaseId
    document_id: DocumentId
    citation: CitationRef
    page_number: PageNumber
    text_status: PageTextStatus
    text: Annotated[str, StringConstraints(max_length=MAX_PAGE_TEXT_CHARS)] | None
    truncated: bool

    @model_validator(mode="after")
    def _text_matches_status(self) -> Self:
        _check_page_citation(self.citation, self.case_id, self.document_id)
        # A page must cite itself, so a citation never opens a different page's text.
        if parse_citation_id(self.citation.citation_id).parts["locator"] != f"p{self.page_number}":
            raise ValueError("the citation must point at this page")
        has_text = self.text_status is PageTextStatus.EXTRACTED
        if has_text != (self.text is not None):
            raise ValueError("only an extracted page carries text")
        if self.truncated and not has_text:
            raise ValueError("a page without text cannot be truncated")
        return self


class DocumentUploadResult(ContractModel):
    """``duplicate`` means this case already had the same file; the existing record is returned."""

    document: CaseDocument
    duplicate: bool


class CaseDocumentsRead(ReadResult[list[CaseDocument]]):
    """Uploaded documents for a case. No uploads reads as ``unavailable/not_supplied``."""


def extraction_status_for(page_count: int, pages_with_text: int) -> ExtractionStatus:
    if pages_with_text == 0:
        return ExtractionStatus.NOT_EXTRACTED
    if pages_with_text < page_count:
        return ExtractionStatus.PARTIAL
    return ExtractionStatus.EXTRACTED


def _check_page_citation(citation: CitationRef, case_id: str, document_id: str) -> None:
    if citation.kind is not CitationKind.DOCUMENT:
        raise ValueError("document pages are cited with D citations")
    parsed = parse_citation_id(citation.citation_id)
    if parsed.case_id != case_id or parsed.parts["document_id"] != document_id:
        raise ValueError(f"{citation.citation_id} belongs to a different document")
