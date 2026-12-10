from __future__ import annotations

import json
import logging

from investigator.logging_config import JsonFormatter, request_id_var


def _record(**extra: object) -> logging.LogRecord:
    record = logging.LogRecord("investigator.test", logging.INFO, __file__, 1, "hello", (), None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_formats_one_json_object_with_allowed_fields_only() -> None:
    line = JsonFormatter().format(_record(status=200, path="/api/health", chat_text="secret"))

    payload = json.loads(line)
    assert payload["message"] == "hello"
    assert payload["status"] == 200
    assert payload["path"] == "/api/health"
    assert "chat_text" not in payload


def test_includes_the_current_request_id() -> None:
    token = request_id_var.set("req_testtesttest")
    try:
        payload = json.loads(JsonFormatter().format(_record()))
    finally:
        request_id_var.reset(token)

    assert payload["request_id"] == "req_testtesttest"
