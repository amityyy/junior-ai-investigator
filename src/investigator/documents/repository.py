"""Document metadata and page text in local SQLite. Every query is scoped by case ID, so a
document ID from one case never resolves on another."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pydantic import TypeAdapter

from investigator.contracts.documents import (
    CaseDocument,
    DocumentCategory,
    DocumentMediaType,
    DocumentProvenance,
    DocumentWarning,
    extraction_status_for,
)
from investigator.documents.extraction import ExtractedPage
from investigator.storage.sqlite import connect

_WARNINGS = TypeAdapter(list[DocumentWarning])

# pages_with_text is derived from the page rows, so it can never disagree with them.
_SELECT_DOCUMENTS = """
SELECT d.*,
       (SELECT COUNT(*) FROM case_document_pages AS p
         WHERE p.case_id = d.case_id AND p.document_id = d.document_id
           AND p.page_text IS NOT NULL) AS pages_with_text
  FROM case_documents AS d
"""


@dataclass(frozen=True, slots=True)
class PageRecord:
    number: int
    text: str | None
    char_count: int
    truncated: bool


class DocumentWriter:
    """Writes inside one ``BEGIN IMMEDIATE`` transaction, so numbering and duplicate checks
    cannot race with another upload."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def find_by_sha256(self, case_id: str, sha256: str) -> CaseDocument | None:
        row = self._connection.execute(
            f"{_SELECT_DOCUMENTS} WHERE d.case_id = ? AND d.sha256 = ?", (case_id, sha256)
        ).fetchone()
        return None if row is None else _document(row)

    def next_document_id(self, case_id: str) -> str:
        # Numbers are per case and never reused, so an existing D citation keeps its meaning.
        row = self._connection.execute(
            "SELECT COALESCE(MAX(document_number), 0) + 1 FROM case_documents WHERE case_id = ?",
            (case_id,),
        ).fetchone()
        return f"doc-{int(row[0])}"

    def insert(self, document: CaseDocument, pages: Sequence[ExtractedPage]) -> None:
        self._connection.execute(
            """
            INSERT INTO case_documents (
                case_id, document_id, document_number, source_id, category, title, file_name,
                media_type, size_bytes, sha256, page_count, mentions_case_claim_number,
                warnings_json, uploaded_by, uploaded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                document.case_id,
                document.document_id,
                int(document.document_id.removeprefix("doc-")),
                document.source_id,
                document.category.value,
                document.title,
                document.file_name,
                document.media_type.value,
                document.size_bytes,
                document.sha256,
                document.page_count,
                document.mentions_case_claim_number,
                # Warnings are fixed at upload time, so they are stored as one JSON column.
                _WARNINGS.dump_json(document.warnings).decode("utf-8"),
                document.uploaded_by,
                document.uploaded_at.isoformat(),
            ),
        )
        self._connection.executemany(
            """
            INSERT INTO case_document_pages
                (case_id, document_id, page_number, page_text, char_count, truncated)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    document.case_id,
                    document.document_id,
                    page.number,
                    page.text,
                    len(page.text or ""),
                    page.truncated,
                )
                for page in pages
            ],
        )


class SqliteDocumentRepository:
    def __init__(self, sqlite_path: Path) -> None:
        self._path = sqlite_path

    @contextmanager
    def write(self) -> Iterator[DocumentWriter]:
        with closing(connect(self._path)) as connection:
            # IMMEDIATE takes the write lock up front, before the duplicate check reads.
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield DocumentWriter(connection)
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT")

    def documents(self, case_id: str) -> list[CaseDocument]:
        with closing(connect(self._path)) as connection:
            rows = connection.execute(
                f"{_SELECT_DOCUMENTS} WHERE d.case_id = ? ORDER BY d.document_number", (case_id,)
            ).fetchall()
        return [_document(row) for row in rows]

    def get(self, case_id: str, document_id: str) -> CaseDocument | None:
        with closing(connect(self._path)) as connection:
            row = connection.execute(
                f"{_SELECT_DOCUMENTS} WHERE d.case_id = ? AND d.document_id = ?",
                (case_id, document_id),
            ).fetchone()
        return None if row is None else _document(row)

    def pages(self, case_id: str, document_id: str) -> list[PageRecord]:
        with closing(connect(self._path)) as connection:
            rows = connection.execute(
                "SELECT * FROM case_document_pages WHERE case_id = ? AND document_id = ? "
                "ORDER BY page_number",
                (case_id, document_id),
            ).fetchall()
        return [_page(row) for row in rows]

    def page(self, case_id: str, document_id: str, page_number: int) -> PageRecord | None:
        with closing(connect(self._path)) as connection:
            row = connection.execute(
                "SELECT * FROM case_document_pages "
                "WHERE case_id = ? AND document_id = ? AND page_number = ?",
                (case_id, document_id, page_number),
            ).fetchone()
        return None if row is None else _page(row)


def _document(row: sqlite3.Row) -> CaseDocument:
    # SQLite stores the tri-state claim check as NULL (not checked), 0 or 1.
    mentions = row["mentions_case_claim_number"]
    return CaseDocument(
        case_id=row["case_id"],
        document_id=row["document_id"],
        source_id=row["source_id"],
        # Every stored row came from an upload; there is no other provenance yet.
        provenance=DocumentProvenance.INVESTIGATOR_SUPPLIED,
        category=DocumentCategory(row["category"]),
        title=row["title"],
        file_name=row["file_name"],
        media_type=DocumentMediaType(row["media_type"]),
        size_bytes=row["size_bytes"],
        sha256=row["sha256"],
        page_count=row["page_count"],
        pages_with_text=row["pages_with_text"],
        extraction_status=extraction_status_for(row["page_count"], row["pages_with_text"]),
        mentions_case_claim_number=None if mentions is None else bool(mentions),
        uploaded_by=row["uploaded_by"],
        uploaded_at=datetime.fromisoformat(row["uploaded_at"]),
        warnings=_WARNINGS.validate_json(row["warnings_json"]),
    )


def _page(row: sqlite3.Row) -> PageRecord:
    return PageRecord(
        number=row["page_number"],
        text=row["page_text"],
        char_count=row["char_count"],
        truncated=bool(row["truncated"]),
    )
