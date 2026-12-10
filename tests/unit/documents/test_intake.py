from __future__ import annotations

import pytest

from investigator.contracts.documents import DocumentMediaType
from investigator.documents.intake import (
    RejectionReason,
    UploadRejectedError,
    check_size,
    clean_file_name,
    clean_title,
    detect_media_type,
)
from investigator.documents.settings import MAX_UPLOAD_BYTES
from tests.builders import image_bytes, pdf_bytes

_M = DocumentMediaType


def _reason(error: pytest.ExceptionInfo[UploadRejectedError]) -> RejectionReason:
    return error.value.reason


@pytest.mark.parametrize(
    ("file_name", "data", "expected"),
    [
        ("invoice.pdf", pdf_bytes(["x"]), _M.PDF),
        ("INVOICE.PDF", pdf_bytes(["x"]), _M.PDF),
        ("notes.txt", b"call notes", _M.TEXT),
        ("payments.csv", b"date,amount\n2025-08-01,100\n", _M.CSV),
        ("scan.png", image_bytes("png"), _M.PNG),
        ("scan.jpg", image_bytes("jpg"), _M.JPEG),
        ("scan.jpeg", image_bytes("jpg"), _M.JPEG),
    ],
)
def test_accepts_each_supported_type(file_name: str, data: bytes, expected: _M) -> None:
    assert detect_media_type(data, file_name, None) is expected


def test_uses_the_declared_type_only_without_a_known_extension() -> None:
    assert detect_media_type(pdf_bytes(["x"]), "upload", "application/pdf") is _M.PDF
    assert detect_media_type(b"plain", "notes.txt", "application/pdf") is _M.TEXT


@pytest.mark.parametrize(
    ("file_name", "data", "reason"),
    [
        ("macro.docx", b"PK\x03\x04", RejectionReason.UNSUPPORTED_TYPE),
        ("page.html", b"<script>alert(1)</script>", RejectionReason.UNSUPPORTED_TYPE),
        ("upload", b"anything", RejectionReason.UNSUPPORTED_TYPE),
        ("invoice.pdf", b"not a pdf", RejectionReason.CONTENT_MISMATCH),
        ("photo.png", image_bytes("jpg"), RejectionReason.CONTENT_MISMATCH),
        ("notes.txt", pdf_bytes(["x"]), RejectionReason.CONTENT_MISMATCH),
        ("notes.txt", b"text\x00with a NUL", RejectionReason.CONTENT_MISMATCH),
    ],
)
def test_rejects_unsupported_or_disguised_files(
    file_name: str, data: bytes, reason: RejectionReason
) -> None:
    with pytest.raises(UploadRejectedError) as error:
        detect_media_type(data, file_name, None)

    assert _reason(error) is reason


def test_checks_the_size_limits() -> None:
    check_size(1)
    check_size(MAX_UPLOAD_BYTES)
    with pytest.raises(UploadRejectedError) as empty:
        check_size(0)
    with pytest.raises(UploadRejectedError) as large:
        check_size(MAX_UPLOAD_BYTES + 1)

    assert _reason(empty) is RejectionReason.EMPTY_FILE
    assert _reason(large) is RejectionReason.TOO_LARGE
    assert "10 MB" in large.value.message


@pytest.mark.parametrize(
    ("raw", "cleaned"),
    [
        ("invoice.pdf", "invoice.pdf"),
        ("../../etc/passwd.txt", "passwd.txt"),
        ("C:\\Users\\me\\scan.png", "scan.png"),
        ("bad\x00\nname.pdf", "badname.pdf"),
        ("", "upload"),
        (None, "upload"),
        ("x" * 300 + ".pdf", "x" * 200),
    ],
)
def test_keeps_only_a_safe_file_name(raw: str | None, cleaned: str) -> None:
    assert clean_file_name(raw) == cleaned


def test_title_defaults_to_the_file_name_without_its_extension() -> None:
    assert clean_title(None, "corrected-invoice.pdf") == "corrected-invoice"
    assert clean_title("  ", "log.txt") == "log"
    assert clean_title("Invoice\nMarch", "a.pdf") == "Invoice March"
