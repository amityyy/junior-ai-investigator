"""Backend settings read from the environment. Secrets stay on the server and out of logs.
Features keep their own variables in ``<feature>/settings.py`` and read them with env_value."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from investigator.contracts.runtime import LiveAIStatus

DEFAULT_SQLITE_PATH = Path(".local") / "investigator.sqlite3"
DEFAULT_FRONTEND_DIST = Path("frontend") / "dist"


class LiveAIReason(StrEnum):
    MISSING_API_KEY = "missing_api_key"
    MISSING_MODEL = "missing_model"


@dataclass(frozen=True, slots=True)
class Settings:
    """Immutable settings for one app instance. Paths are relative to the working directory."""

    sqlite_path: Path = DEFAULT_SQLITE_PATH
    frontend_dist: Path = DEFAULT_FRONTEND_DIST
    openai_model: str | None = None
    log_level: str = "INFO"
    log_file: Path | None = None
    _openai_api_key: str | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if environ is None else environ
        return cls(
            sqlite_path=Path(_clean(env.get("INVESTIGATOR_SQLITE_PATH")) or DEFAULT_SQLITE_PATH),
            frontend_dist=Path(
                _clean(env.get("INVESTIGATOR_FRONTEND_DIST")) or DEFAULT_FRONTEND_DIST
            ),
            openai_model=_clean(env.get("OPENAI_MODEL")),
            log_level=(_clean(env.get("INVESTIGATOR_LOG_LEVEL")) or "INFO").upper(),
            log_file=_path(env.get("INVESTIGATOR_LOG_FILE")),
            _openai_api_key=_clean(env.get("OPENAI_API_KEY")),
        )

    @property
    def has_openai_api_key(self) -> bool:
        return self._openai_api_key is not None

    def openai_api_key(self) -> str | None:
        """Return the key for the model client only. Never log or serialize it."""
        return self._openai_api_key

    def live_ai_status(self) -> LiveAIStatus:
        if not self.has_openai_api_key:
            return LiveAIStatus(enabled=False, reason_code=LiveAIReason.MISSING_API_KEY)
        if self.openai_model is None:
            return LiveAIStatus(enabled=False, reason_code=LiveAIReason.MISSING_MODEL)
        return LiveAIStatus(enabled=True, model=self.openai_model)


def env_value(name: str, environ: Mapping[str, str] | None = None) -> str | None:
    """Read one variable, treating unset, empty and whitespace-only values as unset."""
    return _clean((os.environ if environ is None else environ).get(name))


def _path(value: str | None) -> Path | None:
    cleaned = _clean(value)
    return Path(cleaned) if cleaned else None


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


__all__ = [
    "DEFAULT_FRONTEND_DIST",
    "DEFAULT_SQLITE_PATH",
    "LiveAIReason",
    "Settings",
    "env_value",
]
