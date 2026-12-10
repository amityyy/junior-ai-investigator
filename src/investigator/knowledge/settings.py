"""Knowledge settings. ``DATABASE_URL`` may hold a password, so it is never logged or printed."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from investigator.config import env_value

DEFAULT_BUNDLE_DIR = Path("data") / "knowledge"


@dataclass(frozen=True, slots=True)
class KnowledgeSettings:
    database_url: str | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> KnowledgeSettings:
        return cls(database_url=env_value("DATABASE_URL", environ))
