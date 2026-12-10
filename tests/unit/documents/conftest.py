from __future__ import annotations

from pathlib import Path

import pytest

from investigator.documents import DocumentService, LocalDocumentStore, SqliteDocumentRepository
from investigator.referrals import CsvReferralReader
from investigator.storage.sqlite import migrate
from tests.support import EDGE_CASES_CSV, FIXED_UPLOADED_AT


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "state.sqlite3"
    migrate(path)
    return path


@pytest.fixture
def store(tmp_path: Path) -> LocalDocumentStore:
    return LocalDocumentStore(tmp_path / "documents")


@pytest.fixture
def service(database: Path, store: LocalDocumentStore) -> DocumentService:
    """Documents for the synthetic edge-case referrals (C9001 has claim number CLM-9001)."""
    return DocumentService(
        referrals=CsvReferralReader(EDGE_CASES_CSV),
        store=store,
        repository=SqliteDocumentRepository(database),
        clock=lambda: FIXED_UPLOADED_AT,
    )
