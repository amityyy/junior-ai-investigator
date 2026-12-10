"""Upload, list and read documents on one case. Uploading never changes an assessment,
a review status or a safety hold; it only adds investigator-supplied evidence."""

from __future__ import annotations

import hashlib
import logging
import re
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from investigator.contracts.citations import CitationKind, CitationRef, document_citation
from investigator.contracts.common import KnownReasonCode, SourceStatus
from investigator.contracts.documents import (
    MAX_PAGE_TEXT_CHARS,
    CaseDocument,
    CaseDocumentDetail,
    CaseDocumentsRead,
    DocumentCategory,
    DocumentPage,
    DocumentPageSummary,
    DocumentProvenance,
    DocumentUploadResult,
    DocumentWarning,
    DocumentWarningCode,
    PageTextStatus,
    extraction_status_for,
)
from investigator.documents.claim_numbers import ClaimNumberCheck, check_claim_numbers
from investigator.documents.extraction import ExtractedPage, extract_pages
from investigator.documents.intake import (
    check_size,
    clean_file_name,
    clean_title,
    detect_media_type,
)
from investigator.documents.repository import PageRecord, SqliteDocumentRepository
from investigator.documents.store import DocumentStore
from investigator.referrals import Referral, ReferralReader
from investigator.sources import INVESTIGATOR_UPLOAD_SOURCE_ID

# There is no sign-in in this local prototype; per-user identity is future work.
LOCAL_UPLOADER = "Local investigator"

_LOCATOR = re.compile(r"p([1-9][0-9]*)")
# Match the contract limits on warning messages and citation labels.
_MAX_MESSAGE = 300
_MAX_LABEL = 200

logger = logging.getLogger("investigator.documents")


class DocumentNotFoundError(LookupError):
    """No such document on this case. Also raised when it exists only on another case."""

    def __init__(self, case_id: str, document_id: str) -> None:
        super().__init__(f"{document_id} is not on case {case_id}")
        self.case_id = case_id
        self.document_id = document_id


class PageNotFoundError(LookupError):
    def __init__(self, document_id: str, locator: str) -> None:
        super().__init__(f"{document_id} has no page {locator}")
        self.document_id = document_id
        self.locator = locator


class CaseDocumentReader(Protocol):
    """The read side later citation and chat adapters use."""

    def list_documents(self, case_id: str) -> CaseDocumentsRead: ...

    def read_excerpt(self, case_id: str, document_id: str, locator: str) -> DocumentPage: ...


@dataclass(frozen=True, slots=True)
class UploadedFile:
    data: bytes
    # As the browser sent them: hints only, checked against the bytes before use.
    file_name: str | None
    declared_media_type: str | None
    category: DocumentCategory = DocumentCategory.OTHER
    title: str | None = None


def _now() -> datetime:
    # Whole seconds keep stored timestamps short and stable in API responses.
    return datetime.now(UTC).replace(microsecond=0)


class DocumentService:
    def __init__(
        self,
        *,
        referrals: ReferralReader,
        store: DocumentStore,
        repository: SqliteDocumentRepository,
        clock: Callable[[], datetime] = _now,
        uploader: str = LOCAL_UPLOADER,
    ) -> None:
        self._referrals = referrals
        self._store = store
        self._repository = repository
        self._clock = clock
        self._uploader = uploader

    def upload(self, case_id: str, upload: UploadedFile) -> DocumentUploadResult:
        """Validate, extract and store a file. The same file twice returns the first record."""
        # Look up the case first: an unknown case stores nothing and reveals nothing.
        referral = self._referral(case_id)
        check_size(len(upload.data))
        file_name = clean_file_name(upload.file_name)
        media_type = detect_media_type(upload.data, file_name, upload.declared_media_type)
        # Extract before writing anything, so a rejected file leaves no trace.
        pages = extract_pages(media_type, upload.data)
        sha256 = hashlib.sha256(upload.data).hexdigest()
        texts = [(page.number, page.text) for page in pages if page.text is not None]
        # No text means the claim number was not checked, which differs from "not found".
        claim_check = check_claim_numbers(texts, referral.claim_number) if texts else None

        document_id: str | None = None
        try:
            with self._repository.write() as writer:
                # Duplicates are per case: the same file on another case is a separate record.
                existing = writer.find_by_sha256(case_id, sha256)
                if existing is not None:
                    return DocumentUploadResult(document=existing, duplicate=True)
                document = CaseDocument(
                    case_id=case_id,
                    document_id=writer.next_document_id(case_id),
                    source_id=INVESTIGATOR_UPLOAD_SOURCE_ID,
                    provenance=DocumentProvenance.INVESTIGATOR_SUPPLIED,
                    category=upload.category,
                    title=clean_title(upload.title, file_name),
                    file_name=file_name,
                    media_type=media_type,
                    size_bytes=len(upload.data),
                    sha256=sha256,
                    page_count=len(pages),
                    pages_with_text=len(texts),
                    extraction_status=extraction_status_for(len(pages), len(texts)),
                    mentions_case_claim_number=(
                        None if claim_check is None else claim_check.mentions_case_claim_number
                    ),
                    uploaded_by=self._uploader,
                    uploaded_at=self._clock(),
                    warnings=_warnings(pages, claim_check, referral.claim_number),
                )
                # Save the original before the metadata insert; the except block undoes it.
                self._store.save(case_id, document.document_id, upload.data)
                document_id = document.document_id
                writer.insert(document, pages)
        except BaseException:
            # The metadata rolled back, so remove the original it would have pointed to.
            if document_id is not None:
                self._store.delete(case_id, document_id)
            raise
        logger.info(
            # IDs and counts only; file names and contents never go to the logs.
            "stored %s on %s: %s, %d page(s), %s",
            document.document_id,
            case_id,
            media_type.value,
            document.page_count,
            document.extraction_status.value,
        )
        return DocumentUploadResult(document=document, duplicate=False)

    def list_documents(self, case_id: str) -> CaseDocumentsRead:
        self._referral(case_id)
        source = INVESTIGATOR_UPLOAD_SOURCE_ID
        try:
            documents = self._repository.documents(case_id)
        except sqlite3.Error:
            # A failed read is "error", never an empty list that looks like "no uploads".
            logger.exception("could not list documents for %s", case_id)
            return CaseDocumentsRead(
                status=SourceStatus.ERROR, source_id=source, reason_code=KnownReasonCode.READ_FAILED
            )
        if not documents:
            # No connected system supplies documents, so "none uploaded" is not "no records".
            return CaseDocumentsRead(
                status=SourceStatus.UNAVAILABLE,
                source_id=source,
                reason_code=KnownReasonCode.NOT_SUPPLIED,
            )
        return CaseDocumentsRead(status=SourceStatus.AVAILABLE, source_id=source, data=documents)

    def get_document(self, case_id: str, document_id: str) -> CaseDocumentDetail:
        document = self._document(case_id, document_id)
        pages = self._repository.pages(case_id, document_id)
        return CaseDocumentDetail(
            document=document,
            pages=[
                DocumentPageSummary(
                    citation=_page_citation(document, record.number),
                    page_number=record.number,
                    text_status=_text_status(record),
                    char_count=record.char_count,
                )
                for record in pages
            ],
        )

    def read_page(self, case_id: str, document_id: str, page_number: int) -> DocumentPage:
        document = self._document(case_id, document_id)
        record = self._repository.page(case_id, document_id, page_number)
        if record is None:
            raise PageNotFoundError(document_id, f"p{page_number}")
        return DocumentPage(
            case_id=case_id,
            document_id=document_id,
            citation=_page_citation(document, record.number),
            page_number=record.number,
            text_status=_text_status(record),
            text=record.text,
            truncated=record.truncated,
        )

    def read_excerpt(self, case_id: str, document_id: str, locator: str) -> DocumentPage:
        """Read the page a D citation points to, for example locator ``p2``."""
        match = _LOCATOR.fullmatch(locator)
        if match is None:
            raise PageNotFoundError(document_id, locator)
        return self.read_page(case_id, document_id, int(match.group(1)))

    def open_original(self, case_id: str, document_id: str) -> tuple[CaseDocument, bytes]:
        document = self._document(case_id, document_id)
        return document, self._store.open(case_id, document_id)

    def _referral(self, case_id: str) -> Referral:
        # Raises ReferralNotFoundError for an unknown case and ReferralBatchError if unreadable.
        return self._referrals.read_batch().get(case_id)

    def _document(self, case_id: str, document_id: str) -> CaseDocument:
        self._referral(case_id)
        # The lookup is keyed by case too, so another case's doc-1 is simply not found.
        document = self._repository.get(case_id, document_id)
        if document is None:
            raise DocumentNotFoundError(case_id, document_id)
        return document


def _warnings(
    pages: Sequence[ExtractedPage], claim_check: ClaimNumberCheck | None, claim_number: str
) -> list[DocumentWarning]:
    warnings: list[DocumentWarning] = []
    if claim_check is not None and claim_check.other_claim_numbers:
        # Name a few numbers in the message; the full list goes in claim_numbers.
        others = list(claim_check.other_claim_numbers)
        shown = ", ".join(others[:3]) + (" and others" if len(others) > 3 else "")
        found_on = sorted(
            {page for pages in claim_check.other_claim_numbers.values() for page in pages}
        )
        message = (
            f"This document also mentions {shown}. Verify how the claims are related."
            if claim_check.mentions_case_claim_number
            else f"This document mentions {shown}, not this case's claim number {claim_number}. "
            "It is not used as AI evidence."
        )
        warnings.append(
            DocumentWarning(
                code=DocumentWarningCode.OTHER_CLAIM_NUMBER,
                message=_clip(message),
                claim_numbers=others[:10],
                page_numbers=found_on,
            )
        )
    no_text = [page.number for page in pages if page.text is None]
    # Images and scans: say plainly that nothing was read, so no one assumes it was.
    if len(no_text) == len(pages):
        warnings.append(
            DocumentWarning(
                code=DocumentWarningCode.TEXT_NOT_EXTRACTED,
                message="Text not extracted: needs live mode. The file is stored, but its "
                "contents and claim number have not been read.",
            )
        )
    elif no_text:
        needs = "that page needs" if len(no_text) == 1 else "those pages need"
        warnings.append(
            DocumentWarning(
                code=DocumentWarningCode.PARTIAL_TEXT,
                message=f"No text on {_pages(no_text)}; {needs} live mode to read.",
                page_numbers=no_text,
            )
        )
    truncated = [page.number for page in pages if page.truncated]
    if truncated:
        warnings.append(
            DocumentWarning(
                code=DocumentWarningCode.TEXT_TRUNCATED,
                message=f"Only the first {MAX_PAGE_TEXT_CHARS:,} characters of "
                f"{_pages(truncated)} are kept.",
                page_numbers=truncated,
            )
        )
    return warnings


def _page_citation(document: CaseDocument, page_number: int) -> CitationRef:
    return CitationRef(
        citation_id=document_citation(document.case_id, document.document_id, page_number),
        kind=CitationKind.DOCUMENT,
        label=_clip(f"{document.title}, page {page_number}", _MAX_LABEL),
        case_id=document.case_id,
    )


def _text_status(record: PageRecord) -> PageTextStatus:
    return PageTextStatus.NO_TEXT if record.text is None else PageTextStatus.EXTRACTED


def _pages(numbers: Sequence[int]) -> str:
    listed = ", ".join(str(number) for number in numbers)
    return f"page {listed}" if len(numbers) == 1 else f"pages {listed}"


def _clip(text: str, limit: int = _MAX_MESSAGE) -> str:
    # Long titles or claim numbers must not break the contract's length limits.
    return text if len(text) <= limit else f"{text[: limit - 1]}…"
