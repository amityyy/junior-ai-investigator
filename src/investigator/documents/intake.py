"""Intake checks: size, an allowed type, and content that matches the file's extension.
The browser's file name and media type are hints only; the bytes decide."""

from __future__ import annotations

import re
from enum import StrEnum
from pathlib import PurePosixPath

from investigator.contracts.documents import DocumentMediaType
from investigator.documents.settings import MAX_UPLOAD_BYTES

_M = DocumentMediaType

EXTENSIONS: dict[str, DocumentMediaType] = {
    ".pdf": _M.PDF,
    ".txt": _M.TEXT,
    ".csv": _M.CSV,
    ".png": _M.PNG,
    ".jpg": _M.JPEG,
    ".jpeg": _M.JPEG,
}
# Used only when the file name has no recognized extension.
DECLARED_TYPES: dict[str, DocumentMediaType] = {
    **{media_type.value: media_type for media_type in DocumentMediaType},
    "image/jpg": _M.JPEG,
}
ACCEPTED_DESCRIPTION = "PDF, TXT, CSV, PNG or JPG"

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_MAX_NAME = 200


class RejectionReason(StrEnum):
    EMPTY_FILE = "empty_file"
    TOO_LARGE = "too_large"
    UNSUPPORTED_TYPE = "unsupported_type"
    CONTENT_MISMATCH = "content_mismatch"
    UNREADABLE = "unreadable"
    ENCRYPTED = "encrypted"
    TOO_MANY_PAGES = "too_many_pages"
    NOT_UTF8 = "not_utf8"


class UploadRejectedError(ValueError):
    """The file cannot be accepted. The message tells the investigator what to change."""

    def __init__(self, reason: RejectionReason, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


def check_size(size: int) -> None:
    if size == 0:
        raise UploadRejectedError(RejectionReason.EMPTY_FILE, "The file is empty.")
    if size > MAX_UPLOAD_BYTES:
        limit = MAX_UPLOAD_BYTES // (1024 * 1024)
        raise UploadRejectedError(
            RejectionReason.TOO_LARGE, f"The file is larger than the {limit} MB upload limit."
        )


def detect_media_type(data: bytes, file_name: str, declared: str | None) -> DocumentMediaType:
    suffix = PurePosixPath(file_name.lower()).suffix
    # Drop parameters such as "; charset=utf-8" before looking the type up.
    declared_type = (declared or "").split(";", 1)[0].strip().lower()
    expected = EXTENSIONS.get(suffix) or DECLARED_TYPES.get(declared_type)
    if expected is None:
        raise UploadRejectedError(
            RejectionReason.UNSUPPORTED_TYPE, f"Only {ACCEPTED_DESCRIPTION} files are accepted."
        )
    sniffed = _sniff(data)
    if expected in (_M.TEXT, _M.CSV):
        # A renamed binary file must not be stored and shown as text.
        if sniffed is not None or b"\x00" in data:
            raise UploadRejectedError(
                RejectionReason.CONTENT_MISMATCH, "The file contains binary data, not text."
            )
    elif sniffed is not expected:
        # Binary types must carry their signature, so a renamed file cannot pose as a PDF or image.
        raise UploadRejectedError(
            RejectionReason.CONTENT_MISMATCH,
            f"The file's contents do not match its type ({expected.value}).",
        )
    return expected


def clean_file_name(file_name: str | None) -> str:
    """The last path segment without control characters, so it is safe to show and download."""
    # Browsers may send a full Windows or POSIX path; keep only the final name.
    name = _CONTROL.sub("", (file_name or "").replace("\\", "/").rsplit("/", 1)[-1]).strip()
    return (name or "upload")[:_MAX_NAME]


def default_title(file_name: str) -> str:
    stem = PurePosixPath(file_name).stem.strip()
    return stem or file_name


def clean_title(title: str | None, file_name: str) -> str:
    """The investigator's title, or the file name without its extension."""
    # Control characters become spaces so a pasted multi-line title stays readable.
    cleaned = _CONTROL.sub(" ", title or "").strip()
    return (cleaned or default_title(file_name))[:_MAX_NAME]


def _sniff(data: bytes) -> DocumentMediaType | None:
    # The PDF header may follow a little leading junk, which readers tolerate.
    if b"%PDF-" in data[:1024]:
        return _M.PDF
    # PNG and JPEG signatures are fixed bytes at the very start of the file.
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return _M.PNG
    if data.startswith(b"\xff\xd8\xff"):
        return _M.JPEG
    return None
