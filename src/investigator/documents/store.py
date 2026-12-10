"""Where original files live. ``DocumentStore`` saves and opens them by case and document ID;
an approved insurer document system can replace the local adapter later."""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from investigator.contracts.common import CASE_ID_PATTERN
from investigator.contracts.documents import DOCUMENT_ID_PATTERN

_CASE_ID = re.compile(CASE_ID_PATTERN)
_DOCUMENT_ID = re.compile(DOCUMENT_ID_PATTERN)


class DocumentStoreError(RuntimeError):
    """The original file could not be saved or read."""


class DocumentStore(Protocol):
    # Keyed by case and document ID only, so no implementation ever trusts a client path.
    def save(self, case_id: str, document_id: str, data: bytes) -> None: ...

    def open(self, case_id: str, document_id: str) -> bytes: ...

    def delete(self, case_id: str, document_id: str) -> None: ...


@dataclass(frozen=True, slots=True)
class LocalDocumentStore:
    """Files under ``root/<case_id>/<document_id>.original``. Paths come only from validated IDs,
    never from a browser-supplied name."""

    root: Path

    def save(self, case_id: str, document_id: str, data: bytes) -> None:
        path = self._path(case_id, document_id)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # Write then rename, so a crash never leaves a half-written original behind.
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
                handle.write(data)
                temporary = Path(handle.name)
            os.replace(temporary, path)
        except OSError as exc:
            raise DocumentStoreError(f"could not save {case_id}/{document_id}") from exc

    def open(self, case_id: str, document_id: str) -> bytes:
        try:
            return self._path(case_id, document_id).read_bytes()
        except OSError as exc:
            raise DocumentStoreError(f"could not read {case_id}/{document_id}") from exc

    def delete(self, case_id: str, document_id: str) -> None:
        # Used to roll back a failed upload, so a file that is already gone is not an error.
        self._path(case_id, document_id).unlink(missing_ok=True)

    def _path(self, case_id: str, document_id: str) -> Path:
        # Re-check the IDs here too, so a caller bug cannot turn "../" into a path.
        if not _CASE_ID.fullmatch(case_id) or not _DOCUMENT_ID.fullmatch(document_id):
            raise ValueError("invalid case or document ID")
        # A fixed suffix keeps the browser's file name and extension out of the stored path.
        return self.root / case_id / f"{document_id}.original"


def ensure_private(store_dir: Path, public_dirs: Iterable[Path]) -> None:
    """Refuse a store inside a folder the web server publishes, such as the built UI."""
    # Resolve both sides so relative paths and ".." segments cannot hide the overlap.
    store = store_dir.resolve()
    for public in public_dirs:
        if store.is_relative_to(public.resolve()):
            raise ValueError(f"the document store {store_dir} is inside the public folder {public}")
