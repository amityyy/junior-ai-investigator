from __future__ import annotations

import pytest

from investigator.contracts.documents import MAX_PAGE_TEXT_CHARS, DocumentMediaType
from investigator.documents import extraction
from investigator.documents.extraction import ExtractedPage, extract_pages
from investigator.documents.intake import RejectionReason, UploadRejectedError
from tests.builders import image_bytes, pdf_bytes

_M = DocumentMediaType


def _rejected(media_type: _M, data: bytes) -> RejectionReason:
    with pytest.raises(UploadRejectedError) as error:
        extract_pages(media_type, data)
    return error.value.reason


def test_reads_pdf_text_page_by_page() -> None:
    pages = extract_pages(_M.PDF, pdf_bytes(["Invoice line 1", None, "Corrected line"]))

    assert [page.number for page in pages] == [1, 2, 3]
    assert pages[0].text == "SYNTHETIC\nInvoice line 1"
    assert pages[1] == ExtractedPage(2, None)
    assert pages[2].text is not None
    assert "Corrected line" in pages[2].text


def test_rejects_pdfs_it_cannot_read_honestly() -> None:
    assert _rejected(_M.PDF, b"%PDF-1.7 damaged") is RejectionReason.UNREADABLE
    assert _rejected(_M.PDF, pdf_bytes(["x"], encrypted=True)) is RejectionReason.ENCRYPTED
    assert _rejected(_M.PDF, pdf_bytes(["x"] * 21)) is RejectionReason.TOO_MANY_PAGES


def test_twenty_pages_is_the_limit() -> None:
    assert len(extract_pages(_M.PDF, pdf_bytes([None] * 20))) == 20


def test_keeps_the_start_of_an_overlong_page_and_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Shrink the limit rather than build a 20,000-character PDF page.
    monkeypatch.setattr(extraction, "MAX_PAGE_TEXT_CHARS", 12)

    page = extract_pages(_M.PDF, pdf_bytes(["a long page of text"]))[0]

    assert page.text == "SYNTHETIC\na "
    assert page.truncated


def test_reads_text_files_as_utf8_and_splits_long_ones_at_line_breaks() -> None:
    line = "x" * 99 + "\n"
    data = ("\ufeff" + line * 300).encode("utf-8")

    pages = extract_pages(_M.TEXT, data)

    assert len(pages) == 2
    assert all(page.text and len(page.text) <= MAX_PAGE_TEXT_CHARS for page in pages)
    assert pages[0].text is not None
    assert not pages[0].text.startswith("\ufeff")
    assert sum(len(page.text or "") for page in pages) == len(line) * 300 - 2


def test_splits_a_single_very_long_line() -> None:
    pages = extract_pages(_M.CSV, b"a" * (MAX_PAGE_TEXT_CHARS * 2 + 5))

    assert [len(page.text or "") for page in pages] == [MAX_PAGE_TEXT_CHARS] * 2 + [5]


def test_rejects_text_that_is_empty_too_long_or_not_utf8() -> None:
    assert _rejected(_M.TEXT, b" \n\t ") is RejectionReason.EMPTY_FILE
    assert _rejected(_M.TEXT, "caf\u00e9".encode("latin-1")) is RejectionReason.NOT_UTF8
    too_long = b"y" * (MAX_PAGE_TEXT_CHARS * 21)
    assert _rejected(_M.TEXT, too_long) is RejectionReason.TOO_MANY_PAGES


@pytest.mark.parametrize(("kind", "media_type"), [("png", _M.PNG), ("jpg", _M.JPEG)])
def test_images_are_one_page_without_text(kind: str, media_type: _M) -> None:
    assert extract_pages(media_type, image_bytes(kind)) == (ExtractedPage(1, None),)


def test_rejects_a_damaged_image() -> None:
    assert _rejected(_M.PNG, b"\x89PNG\r\n\x1a\nbroken") is RejectionReason.UNREADABLE
