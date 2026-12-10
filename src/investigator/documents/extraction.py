"""Page text from an accepted file. PDFs are read with PyMuPDF; there is no OCR, so scans
and images are stored with no text and marked as needing live mode."""

from __future__ import annotations

from dataclasses import dataclass

import pymupdf

from investigator.contracts.documents import (
    MAX_DOCUMENT_PAGES,
    MAX_PAGE_TEXT_CHARS,
    DocumentMediaType,
)
from investigator.documents.intake import RejectionReason, UploadRejectedError

_M = DocumentMediaType
# PyMuPDF raises RuntimeError subclasses for documents and raw MuPDF errors for images.
_READ_ERRORS = (RuntimeError, ValueError, pymupdf.mupdf.FzErrorBase)


@dataclass(frozen=True, slots=True)
class ExtractedPage:
    number: int
    text: str | None
    truncated: bool = False


def extract_pages(media_type: DocumentMediaType, data: bytes) -> tuple[ExtractedPage, ...]:
    match media_type:
        case _M.PDF:
            return _pdf_pages(data)
        case _M.TEXT | _M.CSV:
            return _text_pages(data)
        case _M.PNG | _M.JPEG:
            # No OCR offline: the image is one page with no text until live mode reads it.
            _check_image(data)
            return (ExtractedPage(1, None),)


def _pdf_pages(data: bytes) -> tuple[ExtractedPage, ...]:
    # MuPDF prints parser complaints to stderr; failures are reported through the API instead.
    pymupdf.TOOLS.mupdf_display_errors(False)
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except _READ_ERRORS:
        raise _unreadable("The PDF could not be opened. It may be damaged.") from None
    with document:
        # Reject rather than store a file whose text we could never show or check.
        if document.needs_pass or document.is_encrypted:
            raise UploadRejectedError(
                RejectionReason.ENCRYPTED,
                "The PDF is password-protected. Remove the password and upload it again.",
            )
        _check_page_count(document.page_count)
        pages = []
        for index in range(document.page_count):
            try:
                text = document[index].get_text("text")
            except _READ_ERRORS:
                # One unreadable page should not hide the others; it is shown as having no text.
                text = ""
            pages.append(_page(index + 1, text))
    return tuple(pages)


def _text_pages(data: bytes) -> tuple[ExtractedPage, ...]:
    try:
        # utf-8-sig also drops the byte-order mark that spreadsheet CSV exports add.
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise UploadRejectedError(
            RejectionReason.NOT_UTF8, "Text and CSV files must be UTF-8 encoded."
        ) from None
    # Normalize line endings so page splits and character counts match on every platform.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise UploadRejectedError(RejectionReason.EMPTY_FILE, "The file has no text.")
    sections = _split_lines(text, MAX_PAGE_TEXT_CHARS)
    _check_page_count(len(sections))
    return tuple(_page(number, section) for number, section in enumerate(sections, start=1))


def _split_lines(text: str, limit: int) -> list[str]:
    """Group whole lines into sections of at most ``limit`` characters, used as pages."""
    sections: list[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        # A single line longer than a page is cut into page-sized pieces.
        while len(line) > limit:
            if current:
                sections.append(current)
                current = ""
            sections.append(line[:limit])
            line = line[limit:]
        # Start a new page rather than split a line across two pages.
        if len(current) + len(line) > limit:
            sections.append(current)
            current = ""
        current += line
    if current:
        sections.append(current)
    return sections


def _check_image(data: bytes) -> None:
    # Decode the whole image; opening it alone succeeds even when the data is damaged.
    pymupdf.TOOLS.mupdf_display_errors(False)
    try:
        pymupdf.Pixmap(data)
    except _READ_ERRORS:
        raise _unreadable("The image could not be read. It may be damaged.") from None


def _check_page_count(page_count: int) -> None:
    if page_count < 1:
        raise _unreadable("The file has no pages.")
    if page_count > MAX_DOCUMENT_PAGES:
        raise UploadRejectedError(
            RejectionReason.TOO_MANY_PAGES,
            f"The file has {page_count} pages; the limit is {MAX_DOCUMENT_PAGES}.",
        )


def _page(number: int, text: str) -> ExtractedPage:
    # NUL bytes are dropped: SQLite and JSON clients handle them badly and they carry no meaning.
    cleaned = text.replace("\x00", "").strip()
    if not cleaned:
        # Whitespace only counts as no text, so the page is labeled rather than shown blank.
        return ExtractedPage(number, None)
    if len(cleaned) > MAX_PAGE_TEXT_CHARS:
        return ExtractedPage(number, cleaned[:MAX_PAGE_TEXT_CHARS], truncated=True)
    return ExtractedPage(number, cleaned)


def _unreadable(message: str) -> UploadRejectedError:
    return UploadRejectedError(RejectionReason.UNREADABLE, message)
