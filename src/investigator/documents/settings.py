"""Upload limits and where originals are kept. ``INVESTIGATOR_DOCUMENTS_DIR`` moves them."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from investigator.config import env_value

DOCUMENTS_DIR_ENV = "INVESTIGATOR_DOCUMENTS_DIR"
# Under .local/, which Git ignores and the web server never publishes.
DEFAULT_DOCUMENTS_DIR = Path(".local") / "documents"
# Design plan limit: large enough for a scanned invoice bundle, small enough to read in memory.
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class DocumentSettings:
    store_dir: Path = DEFAULT_DOCUMENTS_DIR

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> DocumentSettings:
        # A relative path resolves from the working directory, like the SQLite path.
        return cls(store_dir=Path(env_value(DOCUMENTS_DIR_ENV, environ) or DEFAULT_DOCUMENTS_DIR))
