from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest

from investigator.contracts.cases import ReviewStatus
from investigator.contracts.review import (
    DispositionRequest,
    DispositionSource,
    FindingDecisionRequest,
    FindingVerdict,
    LaneOverrideRequest,
    NoteCreate,
    RecordsRequestSave,
)
from investigator.contracts.runtime import LiveAIStatus
from investigator.review import (
    SECOND_LOOK_EVERY,
    ReviewBlockedError,
    ReviewService,
    SqliteReviewRepository,
    StaleAssessmentError,
    build_records_request,
)
from investigator.review.repository import ReviewWriter
from investigator.storage.sqlite import connect, migrate
from tests.support import EventLog, WorkspaceFixtureReader

LIVE_OFF = LiveAIStatus(enabled=False, reason_code="missing_api_key")
FIXED = datetime(2026, 1, 16, 9, 0, tzinfo=UTC)


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "review.sqlite3"
    migrate(path)
    return path


@pytest.fixture
def service(database: Path) -> ReviewService:
    reader = WorkspaceFixtureReader()
    return ReviewService(
        lambda case_id: reader.get_case(case_id, LIVE_OFF),
        lambda case_id, assessment_id: (
            reader.get_assessment(case_id, assessment_id, LIVE_OFF).assessment
        ),
        SqliteReviewRepository(database),
        clock=lambda: FIXED,
    )


def test_every_tenth_quick_review_closure_is_marked_for_a_second_look(
    service: ReviewService,
) -> None:
    request = DispositionRequest(
        expected_assessment_id="asm_C9004_v2_d4d4d4d4d4d4",
        status=ReviewStatus.NO_FURTHER_SIU_WORK,
        reason="No strong pattern in the supplied signals.",
        source=DispositionSource.QUICK_REVIEW,
        confirmed=True,
    )

    flags = [service.decide("C9004", request).second_look for _ in range(SECOND_LOOK_EVERY * 2)]

    assert [index + 1 for index, flag in enumerate(flags) if flag] == [10, 20]


def test_saved_decisions_cannot_be_edited_or_deleted(
    service: ReviewService, database: Path
) -> None:
    service.decide(
        "C9001",
        DispositionRequest(
            expected_assessment_id="asm_C9001_v1_a1a1a1a1a1a1",
            status=ReviewStatus.AWAITING_EVIDENCE,
            reason="Requested the payment history.",
        ),
    )

    with closing(connect(database)) as connection:
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            connection.execute("UPDATE case_dispositions SET status = 'no_further_siu_work'")
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            connection.execute("DELETE FROM case_dispositions")


def test_closure_uses_the_current_assessment_after_taking_the_write_lock(
    database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader = WorkspaceFixtureReader()
    before = reader.get_case("C9004", LIVE_OFF)
    summary = before.current_assessment
    ref = summary.ref
    new_ref = ref.model_copy(update={"version": 3, "assessment_id": "asm_C9004_v3_d4d4d4d4d4d4"})
    after = before.model_copy(
        update={"current_assessment": summary.model_copy(update={"ref": new_ref})}
    )
    current = before
    repository = SqliteReviewRepository(database)
    write = repository.write

    @contextmanager
    def write_after_reassessment() -> Iterator[ReviewWriter]:
        nonlocal current
        current = after
        with write() as writer:
            yield writer

    monkeypatch.setattr(repository, "write", write_after_reassessment)
    service = ReviewService(
        lambda _: current,
        lambda case_id, assessment_id: (
            reader.get_assessment(case_id, assessment_id, LIVE_OFF).assessment
        ),
        repository,
    )

    with pytest.raises(StaleAssessmentError) as rejected:
        service.decide(
            "C9004",
            DispositionRequest(
                expected_assessment_id=ref.assessment_id,
                status=ReviewStatus.NO_FURTHER_SIU_WORK,
                reason="Checked the evidence shown.",
                source=DispositionSource.QUICK_REVIEW,
                confirmed=True,
            ),
        )
    assert rejected.value.current == new_ref.assessment_id
    assert repository.dispositions("C9004") == []


def test_lane_moves_and_saved_drafts_cannot_be_deleted(
    service: ReviewService, database: Path
) -> None:
    current = service.review("C9004").current_assessment_id
    service.move_to_verify_next(
        "C9004", LaneOverrideRequest(expected_assessment_id=current, reason="Odd hours.")
    )
    service.save_records_request(
        "C9004", RecordsRequestSave(expected_assessment_id=current, body_markdown="# Draft")
    )

    with closing(connect(database)) as connection:
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            connection.execute("DELETE FROM case_lane_overrides")
        with pytest.raises(sqlite3.DatabaseError, match="versioned, not edited"):
            connection.execute("DELETE FROM case_records_requests")


def test_the_template_never_claims_a_missing_source_has_no_records(
    service: ReviewService,
) -> None:
    body = service.records_request("C9002").body_markdown

    assert "Payment and reversal history for the referred claim" in body
    assert "no records" not in body.lower()
    assert "Nothing is sent from this app" in body
    assert "`E:C9002:duplicate_service_billed`" in body
    # Holds come first; records to request are kept apart from the investigator's own checks.
    records = body.index("## Records to request")
    checks = body.index("## Checks for the investigator")
    assert body.index("Safety limits to resolve first") < records < checks
    assert records < body.index("- [ ] Payment history for both lines\n") < checks
    assert body.index("- [ ] Compare the original and corrected service lines") > checks


def test_the_template_lists_only_accepted_findings_and_labels_notes(
    service: ReviewService,
) -> None:
    current = "asm_C9001_v1_a1a1a1a1a1a1"
    assert service.review("C9001").finding_decisions == []
    before = service.records_request("C9001").body_markdown
    assert "None accepted yet." in before

    service.decide_finding(
        "C9001",
        "f1",
        FindingDecisionRequest(
            expected_assessment_id=current,
            verdict=FindingVerdict.REJECTED,
            reason="The visits match the plan of care.",
        ),
    )
    service.add_note("C9001", NoteCreate(text="Called the agency; logs requested."))
    rejected = service.records_request("C9001").body_markdown
    assert "The duplicate flag with 10 weekly visits" not in rejected
    assert "the investigator's report, not verified evidence" in rejected
    assert "Called the agency; logs requested. (`N:C9001:note-1`)" in rejected

    service.decide_finding(
        "C9001",
        "f1",
        FindingDecisionRequest(expected_assessment_id=current, verdict=FindingVerdict.ACCEPTED),
    )
    accepted = service.records_request("C9001").body_markdown
    assert "The duplicate flag with 10 weekly visits" in accepted
    [latest] = service.review("C9001").finding_decisions
    assert latest.verdict is FindingVerdict.ACCEPTED


def test_the_template_does_not_double_the_period_after_a_deciding_record() -> None:
    reader = WorkspaceFixtureReader()
    case = reader.get_case("C9002", LIVE_OFF)
    record = reader.get_assessment(
        "C9002", case.current_assessment.ref.assessment_id, LIVE_OFF
    ).assessment
    assert record.draft is not None
    # Live drafts often end the deciding record with a full stop.
    hypotheses = [
        item.model_copy(update={"deciding_record": item.deciding_record + "."})
        for item in record.draft.hypotheses
    ]
    record = record.model_copy(
        update={"draft": record.draft.model_copy(update={"hypotheses": hypotheses})}
    )

    body = build_records_request(case, record, [], [])

    assert "The record that decides it: Payment history for both lines.\n" in body
    assert ".." not in body


def test_human_actions_are_logged_against_the_ai_call_without_their_text(
    service: ReviewService, log_events: EventLog
) -> None:
    held = "asm_C9002_v1_b2b2b2b2b2b2"
    with pytest.raises(ReviewBlockedError):
        service.decide(
            "C9002",
            DispositionRequest(
                expected_assessment_id=held,
                status=ReviewStatus.NO_FURTHER_SIU_WORK,
                reason="Looks fine.",
                confirmed=True,
            ),
        )
    with pytest.raises(StaleAssessmentError):
        service.decide(
            "C9004",
            DispositionRequest(
                expected_assessment_id="asm_C9004_v1_d4d4d4d4d4d4",
                status=ReviewStatus.AWAITING_EVIDENCE,
                reason="Requested logs.",
            ),
        )
    service.add_note("C9001", NoteCreate(text="Member says the aide is her daughter."))
    service.decide(
        "C9001",
        DispositionRequest(
            expected_assessment_id="asm_C9001_v1_a1a1a1a1a1a1",
            status=ReviewStatus.ESCALATED_FOR_REVIEW,
            reason="Overlapping visits need a field check.",
        ),
    )

    blocked = log_events.one("review.write_blocked")
    assert (blocked["case_id"], blocked["reason"], blocked["level"]) == (
        "C9002",
        "closure_blocked",
        "WARNING",
    )
    assert blocked["holds"] == ["shared_claim_number", "missing_required_input"]
    stale = log_events.one("review.stale_write_rejected")
    assert stale["current_assessment_id"] == "asm_C9004_v2_d4d4d4d4d4d4"
    saved = log_events.one("review.disposition_saved")
    assert (saved["status"], saved["ai_risk_level"], saved["assessment_id"]) == (
        "escalated_for_review",
        "high",
        "asm_C9001_v1_a1a1a1a1a1a1",
    )
    assert log_events.one("review.note_added")["note_id"] == "note-1"
    # Notes and reasons are the investigator's words: stored in SQLite, never logged.
    logged = json.dumps(log_events.events())
    assert "daughter" not in logged
    assert "field check" not in logged
