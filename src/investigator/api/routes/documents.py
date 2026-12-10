"""Case documents: upload, list, open a page and download the original. Every route checks
the case first, so a document ID from another case returns 404."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Path, Response, UploadFile

from investigator.api.dependencies import DocumentServiceDep
from investigator.api.errors import ApiError, error_responses
from investigator.contracts.common import CASE_ID_PATTERN
from investigator.contracts.documents import (
    DOCUMENT_ID_PATTERN,
    MAX_DOCUMENT_PAGES,
    CaseDocumentDetail,
    CaseDocumentsRead,
    DocumentCategory,
    DocumentMediaType,
    DocumentPage,
    DocumentUploadResult,
)
from investigator.contracts.errors import ErrorCode
from investigator.documents import (
    MAX_UPLOAD_BYTES,
    DocumentNotFoundError,
    DocumentStoreError,
    PageNotFoundError,
    RejectionReason,
    UploadedFile,
    UploadRejectedError,
)
from investigator.referrals import ReferralBatchError, ReferralNotFoundError

router = APIRouter(tags=["documents"])

CaseIdPath = Annotated[str, Path(pattern=CASE_ID_PATTERN, description="Referral case ID")]
DocumentIdPath = Annotated[
    str, Path(pattern=DOCUMENT_ID_PATTERN, description="Document ID on this case, e.g. doc-1")
]
PageNumberPath = Annotated[int, Path(ge=1, le=MAX_DOCUMENT_PAGES, description="Page number")]

_READ_ERRORS = error_responses(ErrorCode.NOT_FOUND, ErrorCode.REFERRALS_UNAVAILABLE)


# One mapping for every route, so the same failure always gets the same code and message.
@contextmanager
def _service_errors(case_id: str) -> Iterator[None]:
    """Translate service failures into the documented API errors."""
    try:
        yield
    except ReferralBatchError:
        raise ApiError(ErrorCode.REFERRALS_UNAVAILABLE) from None
    except ReferralNotFoundError:
        raise ApiError(
            ErrorCode.NOT_FOUND, f"Case {case_id} is not in the referral file."
        ) from None
    except DocumentNotFoundError as exc:
        # Same 404 whether the ID is unused or belongs to another case, so nothing leaks.
        message = f"Document {exc.document_id} is not on case {case_id}."
        raise ApiError(ErrorCode.NOT_FOUND, message) from None
    except PageNotFoundError as exc:
        message = f"Document {exc.document_id} has no page {exc.locator}."
        raise ApiError(ErrorCode.NOT_FOUND, message) from None
    except UploadRejectedError as exc:
        # Oversize maps to the shared 413; the reason detail lets the UI explain the fix.
        code = (
            ErrorCode.PAYLOAD_TOO_LARGE
            if exc.reason is RejectionReason.TOO_LARGE
            else ErrorCode.UPLOAD_REJECTED
        )
        raise ApiError(code, exc.message, details={"reason": exc.reason.value}) from None
    except DocumentStoreError:
        # The metadata exists but the file does not; report it, never serve an empty file.
        raise ApiError(ErrorCode.INTERNAL_ERROR, "The original file could not be read.") from None


@router.post(
    "/cases/{case_id}/documents",
    status_code=201,
    response_model=DocumentUploadResult,
    responses={
        200: {
            "model": DocumentUploadResult,
            "description": "This case already has the same file; the existing record is returned.",
        },
        **error_responses(
            ErrorCode.NOT_FOUND,
            ErrorCode.PAYLOAD_TOO_LARGE,
            ErrorCode.UPLOAD_REJECTED,
            ErrorCode.REFERRALS_UNAVAILABLE,
        ),
    },
)
def upload_document(
    case_id: CaseIdPath,
    file: Annotated[UploadFile, File(description="PDF, TXT, CSV, PNG or JPG, up to 10 MB")],
    service: DocumentServiceDep,
    response: Response,
    category: Annotated[DocumentCategory, Form()] = DocumentCategory.OTHER,
    title: Annotated[str | None, Form(max_length=200)] = None,
) -> DocumentUploadResult:
    """Store a document on this case and extract its text. Never changes status or holds."""
    # A sync route: FastAPI runs it in a worker thread, so PDF parsing never blocks the loop.
    # Read one byte past the limit so an oversized file is detected without reading it all.
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    upload = UploadedFile(
        data=data,
        file_name=file.filename,
        declared_media_type=file.content_type,
        category=category,
        title=title,
    )
    with _service_errors(case_id):
        result = service.upload(case_id, upload)
    # 201 means a new record; 200 tells the client it already had this file.
    if result.duplicate:
        response.status_code = 200
    return result


@router.get("/cases/{case_id}/documents", response_model=CaseDocumentsRead, responses=_READ_ERRORS)
def list_documents(case_id: CaseIdPath, service: DocumentServiceDep) -> CaseDocumentsRead:
    """Documents uploaded to this case, or ``unavailable/not_supplied`` when there are none."""
    with _service_errors(case_id):
        return service.list_documents(case_id)


@router.get(
    "/cases/{case_id}/documents/{document_id}",
    response_model=CaseDocumentDetail,
    responses=_READ_ERRORS,
)
def get_document(
    case_id: CaseIdPath, document_id: DocumentIdPath, service: DocumentServiceDep
) -> CaseDocumentDetail:
    """One document with a D citation for each page."""
    with _service_errors(case_id):
        return service.get_document(case_id, document_id)


@router.get(
    "/cases/{case_id}/documents/{document_id}/pages/{page_number}",
    response_model=DocumentPage,
    responses=_READ_ERRORS,
)
def get_document_page(
    case_id: CaseIdPath,
    document_id: DocumentIdPath,
    page_number: PageNumberPath,
    service: DocumentServiceDep,
) -> DocumentPage:
    """The extracted text of one page, which a D citation opens."""
    with _service_errors(case_id):
        return service.read_page(case_id, document_id, page_number)


@router.get(
    "/cases/{case_id}/documents/{document_id}/file",
    response_class=Response,
    responses={
        200: {
            "description": "The original file, as uploaded",
            "content": {media_type.value: {} for media_type in DocumentMediaType},
        },
        **_READ_ERRORS,
    },
)
def download_document(
    case_id: CaseIdPath, document_id: DocumentIdPath, service: DocumentServiceDep
) -> Response:
    """Download the original. Sent as an attachment, sandboxed, so it never runs in the app."""
    with _service_errors(case_id):
        document, data = service.open_original(case_id, document_id)
    return Response(
        content=data,
        media_type=document.media_type.value,
        headers={
            "Content-Disposition": _attachment(document.file_name),
            # Stop the browser guessing a type, and block scripts if the file is opened anyway.
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            # Case files should not linger in shared browser or proxy caches.
            "Cache-Control": "no-store",
        },
    )


def _attachment(file_name: str) -> str:
    # An ASCII fallback for old clients plus the exact UTF-8 name (RFC 6266).
    fallback = "".join(
        char if char.isascii() and char.isprintable() and char not in '"\\' else "_"
        for char in file_name
    )
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(file_name, safe='')}"
