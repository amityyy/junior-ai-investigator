from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from investigator.contracts import CaseDetail, ErrorEnvelope, QueueResponse
from tests.support import load_example


@pytest.mark.parametrize("path", ["/api/queue", "/api/cases/C1050"])
def test_without_a_batch_reads_say_assessments_are_not_ready(client: TestClient, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 503
    error = ErrorEnvelope.model_validate(response.json()).error
    assert error.code == "assessments_not_ready"
    assert error.retryable is False


def test_queue_returns_the_reader_snapshot_with_current_live_ai(
    fixture_client: TestClient,
) -> None:
    response = fixture_client.get("/api/queue")

    assert response.status_code == 200
    queue = QueueResponse.model_validate(response.json())
    assert [item.case_id for item in queue.items] == ["C9001", "C9002", "C9003", "C9004"]
    # Review status is human-owned: until an investigator decides, every case is not started.
    expected = load_example("queue.fixture.json")
    for item in expected["items"]:
        item["review_status"] = "not_started"
    assert response.json() == expected


def test_case_detail_is_served_by_case_id(fixture_client: TestClient) -> None:
    response = fixture_client.get("/api/cases/C9002")

    assert response.status_code == 200
    assert CaseDetail.model_validate(response.json()).case_id == "C9002"


def test_an_unknown_case_is_a_not_found_error(fixture_client: TestClient) -> None:
    response = fixture_client.get("/api/cases/C0000")

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert "C0000" in error["message"]


@pytest.mark.parametrize("case_id", ["..", "C1050%20OR%201", "-C1050", "C" * 65])
def test_malformed_case_ids_are_rejected_before_lookup(
    fixture_client: TestClient, case_id: str
) -> None:
    response = fixture_client.get(f"/api/cases/{case_id}")

    assert response.status_code in {404, 422}
    assert response.json()["error"]["code"] in {"invalid_request", "not_found"}
