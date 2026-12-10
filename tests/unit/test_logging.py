from __future__ import annotations

import json
import logging
from pathlib import Path

from investigator.config import Settings
from investigator.contracts.assessments import RiskLevel
from investigator.contracts.cases import HoldCode
from investigator.logging_config import JsonFormatter, configure_logging, log_event, request_id_var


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


def _capture(name: str) -> tuple[logging.Logger, list[logging.LogRecord]]:
    # A logger outside "investigator", so the autouse event check does not see dropped fields.
    records: list[logging.LogRecord] = []
    logger = logging.getLogger(name)
    logger.handlers.clear()
    logger.propagate = False
    logger.setLevel(logging.INFO)
    handler = logging.Handler()
    handler.emit = records.append  # type: ignore[method-assign]
    logger.addHandler(handler)
    return logger, records


def test_events_are_flat_json_with_enum_values_and_clipped_strings() -> None:
    logger, records = _capture("logtest.flat")

    log_event(
        logger,
        "assessment.case_completed",
        case_id="C9002",
        risk_level=RiskLevel.HIGH,
        holds=(HoldCode.SHARED_CLAIM_NUMBER,),
        attempts=2,
        reason="x" * 500,
    )

    payload = json.loads(JsonFormatter().format(records[0]))
    assert payload["event"] == payload["message"] == "assessment.case_completed"
    assert (payload["case_id"], payload["risk_level"], payload["attempts"]) == ("C9002", "high", 2)
    assert payload["holds"] == ["shared_claim_number"]
    assert len(payload["reason"]) == 200
    assert "dropped_fields" not in payload


def test_free_text_secrets_and_objects_are_dropped_and_named_never_raised() -> None:
    logger, records = _capture("logtest.drop")

    log_event(
        logger,
        "review.note_added",
        note_id="note-1",
        note_text="Member says the aide is her daughter.",
        api_key="sk-secret",
        file_name="invoice.pdf",
        detail={"text": "case evidence"},
    )

    payload = json.loads(JsonFormatter().format(records[0]))
    assert payload["note_id"] == "note-1"
    assert payload["dropped_fields"] == ["note_text", "api_key", "file_name", "detail"]
    line = json.dumps(payload)
    assert "daughter" not in line
    assert "sk-secret" not in line
    assert "case evidence" not in line


def test_events_also_go_to_the_configured_log_file(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "events.jsonl"
    settings = Settings.from_env({"INVESTIGATOR_LOG_FILE": str(path)})
    configure_logging("INFO", settings.log_file)
    try:
        log_event(logging.getLogger("investigator.test"), "review.note_added", note_id="note-1")
    finally:
        # Detach and close the file so the next test starts without it.
        configure_logging("INFO", None)

    [line] = path.read_text(encoding="utf-8").splitlines()
    assert json.loads(line)["note_id"] == "note-1"
