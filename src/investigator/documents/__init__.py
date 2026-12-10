"""Investigator uploads: intake checks, page extraction, a local document store and case-scoped
reads with D citations. Uploads are investigator-supplied, not verified with a source system."""

from investigator.documents.intake import RejectionReason, UploadRejectedError
from investigator.documents.repository import SqliteDocumentRepository
from investigator.documents.service import (
    LOCAL_UPLOADER,
    CaseDocumentReader,
    DocumentNotFoundError,
    DocumentService,
    PageNotFoundError,
    UploadedFile,
)
from investigator.documents.settings import (
    DEFAULT_DOCUMENTS_DIR,
    DOCUMENTS_DIR_ENV,
    MAX_UPLOAD_BYTES,
    DocumentSettings,
)
from investigator.documents.store import (
    DocumentStore,
    DocumentStoreError,
    LocalDocumentStore,
    ensure_private,
)

__all__ = [
    "DEFAULT_DOCUMENTS_DIR",
    "DOCUMENTS_DIR_ENV",
    "LOCAL_UPLOADER",
    "MAX_UPLOAD_BYTES",
    "CaseDocumentReader",
    "DocumentNotFoundError",
    "DocumentService",
    "DocumentSettings",
    "DocumentStore",
    "DocumentStoreError",
    "LocalDocumentStore",
    "PageNotFoundError",
    "RejectionReason",
    "SqliteDocumentRepository",
    "UploadRejectedError",
    "UploadedFile",
    "ensure_private",
]
