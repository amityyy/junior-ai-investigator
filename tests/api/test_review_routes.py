"""Human review over HTTP: decisions persist, safety limits hold at save time, stale writes
return 409 and change nothing."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from investigator.api.factory import create_app
from investigator.config import Settings
from tests.support import WorkspaceFixtureReader

C9001_V1 = "asm_C9001_v1_a1a1a1a1a1a1"
C9002_V1 = "asm_C9002_v1_b2b2b2b2b2b2"
C9004_V2 = "asm_C9004_v2_d4d4d4d4d4d4"


@pytest.fixture
def reader() -> WorkspaceFixtureReader:
    return WorkspaceFixtureReader()


@pytest.fixture
def api(settings: Settings, reader: WorkspaceFixtureReader) -> Iterator[TestClient]:
    with TestClient(create_app(settings, assessment_reader=reader)) as test_client:
        yield test_client


def _decide(api: TestClient, case_id: str, **body: Any) -> Any:
    return api.post(f"/api/cases/{case_id}/disposition", json=body)


def test_a_decision_is_saved_with_the_ai_call_and_shown_on_queue_and_case(api: TestClient) -> None:
    response = _decide(
        api,
        "C9001",
        expected_assessment_id=C9001_V1,
        status="awaiting_evidence",
        reason="Requested the payment history.",
    )

    assert response.status_code == 201
    record = response.json()
    assert record["disposition_id"] == "disp-1"
    assert record["assessment"]["assessment_id"] == C9001_V1
    assert record["assessment"]["triage_call"] == "likely_genuine_concern"
    queue = {item["case_id"]: item for item in api.get("/api/queue").json()["items"]}
    assert queue["C9001"]["review_status"] == "awaiting_evidence"
    assert api.get("/api/cases/C9001").json()["review_status"] == "awaiting_evidence"
    review = api.get("/api/cases/C9001/review").json()
    assert review["review_status"] == "awaiting_evidence"
    assert [item["disposition_id"] for item in review["dispositions"]] == ["disp-1"]


def test_a_saved_decision_survives_an_app_restart(
    settings: Settings, reader: WorkspaceFixtureReader
) -> None:
    with TestClient(create_app(settings, assessment_reader=reader)) as first:
        assert (
            _decide(
                first,
                "C9001",
                expected_assessment_id=C9001_V1,
                status="escalated_for_review",
                reason="Signals point the same way.",
            ).status_code
            == 201
        )

    with TestClient(create_app(settings, assessment_reader=reader)) as second:
        review = second.get("/api/cases/C9001/review").json()

    assert review["review_status"] == "escalated_for_review"


def test_closing_a_case_with_a_shared_claim_number_is_refused_and_nothing_is_saved(
    api: TestClient,
) -> None:
    response = _decide(
        api,
        "C9002",
        expected_assessment_id=C9002_V1,
        status="no_further_siu_work",
        reason="Looks fine to me.",
        confirmed=True,
    )

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "review_blocked"
    assert error["details"] == {
        "reason": "closure_blocked",
        "holds": "shared_claim_number,missing_required_input",
    }
    review = api.get("/api/cases/C9002/review").json()
    assert review["dispositions"] == []
    assert review["closure"]["allowed"] is False
    assert [hold["code"] for hold in review["closure"]["blocking_holds"]] == [
        "shared_claim_number",
        "missing_required_input",
    ]


def test_a_held_case_can_still_await_evidence_or_be_escalated(api: TestClient) -> None:
    response = _decide(
        api,
        "C9002",
        expected_assessment_id=C9002_V1,
        status="awaiting_evidence",
        reason="Asked why the claim number repeats.",
    )

    assert response.status_code == 201


def test_a_stale_decision_returns_409_and_leaves_the_saved_review_unchanged(
    api: TestClient, reader: WorkspaceFixtureReader
) -> None:
    _decide(
        api,
        "C9001",
        expected_assessment_id=C9001_V1,
        status="awaiting_evidence",
        reason="Requested the payment history.",
    )
    current = reader.reassess("C9001")

    response = _decide(
        api,
        "C9001",
        expected_assessment_id=C9001_V1,
        status="escalated_for_review",
        reason="Escalating based on the old view.",
    )

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "stale_assessment"
    assert error["details"] == {
        "expected_assessment_id": C9001_V1,
        "current_assessment_id": current,
    }
    review = api.get("/api/cases/C9001/review").json()
    assert [item["status"] for item in review["dispositions"]] == ["awaiting_evidence"]
    assert review["current_assessment_id"] == current


def test_closing_needs_explicit_confirmation(api: TestClient) -> None:
    response = _decide(
        api,
        "C9004",
        expected_assessment_id=C9004_V2,
        status="no_further_siu_work",
        reason="No strong pattern.",
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_quick_review_closes_only_eligible_cases(api: TestClient) -> None:
    closed = _decide(
        api,
        "C9004",
        expected_assessment_id=C9004_V2,
        status="no_further_siu_work",
        reason="No strong pattern in the supplied signals.",
        source="quick_review",
        confirmed=True,
    )
    refused = _decide(
        api,
        "C9001",
        expected_assessment_id=C9001_V1,
        status="no_further_siu_work",
        reason="Trying to quick-close a priority case.",
        source="quick_review",
        confirmed=True,
    )

    assert closed.status_code == 201
    assert closed.json()["source"] == "quick_review"
    assert refused.status_code == 409
    assert refused.json()["error"]["details"]["reason"] == "not_quick_review_eligible"


def test_moving_a_quick_review_case_to_verify_next_updates_the_queue_once(api: TestClient) -> None:
    body = {"expected_assessment_id": C9004_V2, "reason": "Billing pattern needs a closer look."}

    moved = api.post("/api/cases/C9004/lane-override", json=body)
    again = api.post("/api/cases/C9004/lane-override", json=body)

    assert moved.status_code == 201
    assert again.status_code == 409
    queue = api.get("/api/queue").json()
    lanes = {item["case_id"]: item["lane"] for item in queue["items"]}
    counts = {count["lane"]: count["count"] for count in queue["lane_counts"]}
    assert lanes["C9004"] == "verify_next"
    assert counts == {"priority_review": 1, "verify_next": 3, "quick_review": 0}
    review = api.get("/api/cases/C9004/review").json()
    assert review["quick_review_eligible"] is False
    assert review["lane_override"]["reason"] == body["reason"]


def test_notes_are_numbered_per_case_cite_as_n_and_list_newest_first(api: TestClient) -> None:
    first = api.post("/api/cases/C9001/notes", json={"text": "Called the provider office."})
    second = api.post("/api/cases/C9001/notes", json={"text": "  Awaiting the invoice.  "})

    assert first.status_code == 201
    assert first.json()["citation_id"] == "N:C9001:note-1"
    assert first.json()["assessment_id"] == C9001_V1
    assert second.json()["text"] == "Awaiting the invoice."
    notes = api.get("/api/cases/C9001/review").json()["notes"]
    assert [note["note_id"] for note in notes] == ["note-2", "note-1"]
    assert api.get("/api/cases/C9001/review").json()["review_status"] == "not_started"


def test_the_records_request_starts_as_a_template_and_saves_versions(api: TestClient) -> None:
    template = api.get("/api/cases/C9002/records-request").json()

    assert (template["origin"], template["version"]) == ("template", 0)
    body = template["body_markdown"]
    assert body.index("appears twice") < body.index("Payment and reversal history")
    assert "not connected to this app" in body
    saved = api.post(
        "/api/cases/C9002/records-request",
        json={"expected_assessment_id": C9002_V1, "body_markdown": body + "\nEdited.\n"},
    )
    assert saved.status_code == 201
    assert (saved.json()["origin"], saved.json()["version"]) == ("edited", 1)
    assert api.get("/api/cases/C9002/records-request").json()["body_markdown"].endswith("Edited.\n")


def test_a_stale_records_request_save_is_refused(
    api: TestClient, reader: WorkspaceFixtureReader
) -> None:
    reader.reassess("C9002")

    response = api.post(
        "/api/cases/C9002/records-request",
        json={"expected_assessment_id": C9002_V1, "body_markdown": "Old draft."},
    )

    assert response.status_code == 409
    assert api.get("/api/cases/C9002/records-request").json()["origin"] == "template"


def test_review_reads_report_a_missing_batch_and_unknown_cases(
    client: TestClient, api: TestClient
) -> None:
    assert client.get("/api/cases/C9001/review").json()["error"]["code"] == "assessments_not_ready"
    missing = api.get("/api/cases/C9999/review")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "not_found")


def _verdict(api: TestClient, case_id: str, finding_id: str, **body: Any) -> Any:
    return api.post(f"/api/cases/{case_id}/findings/{finding_id}/decision", json=body)


def test_a_finding_verdict_is_pinned_to_the_assessment_and_the_latest_one_counts(
    api: TestClient,
) -> None:
    rejected = _verdict(
        api,
        "C9001",
        "f1",
        expected_assessment_id=C9001_V1,
        verdict="rejected",
        reason="The visit count matches the plan of care.",
    )
    accepted = _verdict(api, "C9001", "f1", expected_assessment_id=C9001_V1, verdict="accepted")

    assert rejected.status_code == accepted.status_code == 201
    digest = api.get("/api/cases/C9001").json()["current_assessment"]["ref"]["digest"]
    assert rejected.json()["assessment_digest"] == digest
    [latest] = api.get("/api/cases/C9001/review").json()["finding_decisions"]
    assert latest["verdict"] == "accepted"
    assert latest["assessment_id"] == C9001_V1
    # A verdict is a review record, not a case decision.
    assert api.get("/api/cases/C9001").json()["review_status"] == "not_started"


def test_rejecting_a_finding_needs_a_reason(api: TestClient) -> None:
    response = _verdict(api, "C9001", "f1", expected_assessment_id=C9001_V1, verdict="rejected")

    assert response.status_code == 422
    assert api.get("/api/cases/C9001/review").json()["finding_decisions"] == []


def test_a_finding_that_is_not_on_the_assessment_is_404(api: TestClient) -> None:
    unknown = _verdict(api, "C9001", "f9", expected_assessment_id=C9001_V1, verdict="accepted")
    fallback = _verdict(
        api,
        "C9003",
        "f1",
        expected_assessment_id="asm_C9003_v1_c3c3c3c3c3c3",
        verdict="accepted",
    )

    assert unknown.status_code == fallback.status_code == 404
    assert unknown.json()["error"]["code"] == "not_found"


def test_a_stale_finding_verdict_returns_409_and_saves_nothing(
    api: TestClient, reader: WorkspaceFixtureReader
) -> None:
    current = reader.reassess("C9001")

    response = _verdict(api, "C9001", "f1", expected_assessment_id=C9001_V1, verdict="accepted")

    assert response.status_code == 409
    assert response.json()["error"]["details"] == {
        "expected_assessment_id": C9001_V1,
        "current_assessment_id": current,
    }
    assert api.get("/api/cases/C9001/review").json()["finding_decisions"] == []
