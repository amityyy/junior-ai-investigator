"""Structured JSON logging with the request ID attached to every record.
Log operations and outcomes only; never keys, chat text, notes or file contents."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping
from contextvars import ContextVar
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

_EXTRA_FIELDS = ("method", "path", "status", "duration_ms", "error_code")
_HANDLER_NAME = "investigator-json"
_FILE_HANDLER_NAME = "investigator-json-file"

_EVENT_NAME = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
_FIELD_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_RESERVED = frozenset({"ts", "level", "logger", "message", "event", "request_id", "exception"})
# Names that would carry what the logs must never hold: free text, secrets or file contents.
_FORBIDDEN = re.compile(
    r"(^|_)(text|body|note|notes|message|question|reply|prompt|content|contents|key|"
    r"secret|token|password|file_name|title)($|_)"
)
_SAFE_SUFFIXES = ("_id", "_ids", "_count")
_MAX_STRING = 200
_MAX_ITEMS = 20

Scalar = str | int | float | bool | None


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = getattr(record, "request_id", None) or request_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        for name in _EXTRA_FIELDS:
            value = getattr(record, name, None)
            if value is not None:
                payload[name] = value
        event = getattr(record, "event", None)
        if isinstance(event, str):
            payload["event"] = event
            fields = getattr(record, "event_fields", None)
            if isinstance(fields, Mapping):
                payload.update(fields)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def log_event(
    logger: logging.Logger, event: str, *, level: int = logging.INFO, **fields: Any
) -> None:
    """Write one structured event, e.g. ``assessment.case_completed``, as a JSON line.
    Fields whose name suggests free text, secrets or file contents are dropped and named in
    ``dropped_fields``, so logging can never fail the request it describes."""
    clean: dict[str, Scalar | list[Scalar]] = {}
    dropped: list[Scalar] = []
    for name, value in fields.items():
        # IDs and counts are safe even when their subject is not, e.g. note_id.
        risky = not name.endswith(_SAFE_SUFFIXES) and _FORBIDDEN.search(name)
        shown = _field_value(value)
        if not _FIELD_NAME.fullmatch(name) or name in _RESERVED or risky or shown is _UNLOGGABLE:
            dropped.append(name[:64])
            continue
        clean[name] = shown
    if dropped:
        clean["dropped_fields"] = dropped
    logger.log(level, event, extra={"event": event, "event_fields": clean})


def is_event_name(event: str) -> bool:
    return _EVENT_NAME.fullmatch(event) is not None


_UNLOGGABLE: Any = object()


def _field_value(value: Any) -> Any:
    if isinstance(value, list | tuple | set | frozenset):
        items = sorted(value, key=str) if isinstance(value, set | frozenset) else list(value)
        shown = [_scalar(item) for item in items[:_MAX_ITEMS]]
        return _UNLOGGABLE if _UNLOGGABLE in shown else shown
    return _scalar(value)


def _scalar(value: Any) -> Any:
    if isinstance(value, Enum):
        value = value.value
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        # IDs and reason codes are short; clipping keeps a stray long string out of the logs.
        return value if len(value) <= _MAX_STRING else f"{value[: _MAX_STRING - 1]}…"
    # Objects could serialize anything, including case text, so they are never logged.
    return _UNLOGGABLE


def configure_logging(level: str = "INFO", log_file: Path | None = None) -> None:
    """Attach one JSON handler to the ``investigator`` logger, plus a JSON-lines file when
    ``log_file`` is set. Safe to call repeatedly."""
    logger = logging.getLogger("investigator")
    logger.setLevel(level)
    logger.propagate = False
    if not any(handler.get_name() == _HANDLER_NAME for handler in logger.handlers):
        handler = logging.StreamHandler()
        handler.set_name(_HANDLER_NAME)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
    _configure_file(logger, log_file)


def _configure_file(logger: logging.Logger, log_file: Path | None) -> None:
    existing = next((h for h in logger.handlers if h.get_name() == _FILE_HANDLER_NAME), None)
    target = str(log_file.resolve()) if log_file is not None else None
    if existing is not None:
        if isinstance(existing, logging.FileHandler) and existing.baseFilename == target:
            return
        logger.removeHandler(existing)
        existing.close()
    if log_file is None:
        return
    log_file.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(log_file, encoding="utf-8")
    handler.set_name(_FILE_HANDLER_NAME)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
