from __future__ import annotations

from pathlib import Path

import pytest

from investigator.documents import (
    DocumentSettings,
    DocumentStoreError,
    LocalDocumentStore,
    ensure_private,
)


def test_saves_and_opens_originals_by_case_and_document_id(tmp_path: Path) -> None:
    store = LocalDocumentStore(tmp_path)

    store.save("C9001", "doc-1", b"original bytes")

    assert store.open("C9001", "doc-1") == b"original bytes"
    assert (tmp_path / "C9001" / "doc-1.original").read_bytes() == b"original bytes"
    assert [path.name for path in (tmp_path / "C9001").iterdir()] == ["doc-1.original"]


@pytest.mark.parametrize(
    ("case_id", "document_id"),
    [("..", "doc-1"), ("C9001", "../doc-1"), ("C9001/x", "doc-1"), ("C9001", "doc-0")],
)
def test_never_builds_a_path_from_an_unvalidated_id(
    tmp_path: Path, case_id: str, document_id: str
) -> None:
    with pytest.raises(ValueError, match="invalid"):
        LocalDocumentStore(tmp_path).save(case_id, document_id, b"x")


def test_a_missing_original_is_a_store_error_and_delete_is_idempotent(tmp_path: Path) -> None:
    store = LocalDocumentStore(tmp_path)

    with pytest.raises(DocumentStoreError):
        store.open("C9001", "doc-1")
    store.delete("C9001", "doc-1")


def test_refuses_a_store_inside_a_public_folder(tmp_path: Path) -> None:
    public = tmp_path / "frontend" / "dist"

    with pytest.raises(ValueError, match="public"):
        ensure_private(public / "uploads", [public])
    ensure_private(tmp_path / ".local" / "documents", [public])


def test_settings_read_the_store_folder_from_the_environment() -> None:
    assert DocumentSettings.from_env({}).store_dir == Path(".local") / "documents"
    configured = DocumentSettings.from_env({"INVESTIGATOR_DOCUMENTS_DIR": "D:/case-files"})
    assert configured.store_dir == Path("D:/case-files")
