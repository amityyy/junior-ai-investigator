from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from investigator.contracts.cases import ReviewStatus
from investigator.contracts.review import (
    DispositionRequest,
    DispositionSource,
    LaneOverrideRequest,
    RecordsRequestSave,
)
from investigator.contracts.runtime import LiveAIStatus
from investigator.review import (
    SECOND_LOOK_EVERY,
    ReviewService,
    SqliteReviewRepository,
    build_records_request,
)
from investigator.storage.sqlite import connect, migrate
from tests.support import WorkspaceFixtureReader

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


def test_the_template_never_claims_a_missing_source_has_no_records() -> None:
    case = WorkspaceFixtureReader().get_case("C9002", LIVE_OFF)

    body = build_records_request(case)

    assert "Payment and reversal history for the referred claim" in body
    assert "no records" not in body.lower()
    assert "Nothing is sent from this app" in body
    assert "`E:C9002:duplicate_service_billed`" in body
