from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel

from investigator.api.errors import ApiError
from investigator.api.factory import create_app
from investigator.config import Settings
from investigator.contracts import ErrorEnvelope
from investigator.contracts.errors import ErrorCode


class Payload(BaseModel):
    question: str
    count: int


@pytest.fixture
def probe_client(settings: Settings) -> Iterator[TestClient]:
    """The real app plus test-only routes that fail in controlled ways."""
    app = create_app(settings)
    probe = APIRouter()

    @probe.get("/api/_probe/boom")
    def boom() -> None:
        raise RuntimeError("database password is hunter2")

    @probe.get("/api/_probe/stale")
    def stale() -> None:
        raise ApiError(
            ErrorCode.STALE_ASSESSMENT,
            details={"expected_assessment_id": "a", "current_assessment_id": "b"},
        )

    @probe.post("/api/_probe/echo")
    def echo(payload: Payload) -> Payload:
        return payload

    app.include_router(probe)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def _error(response_json: object) -> ErrorEnvelope:
    return ErrorEnvelope.model_validate(response_json)


def test_every_response_carries_a_request_id(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.headers["X-Request-ID"].startswith("req_")


def test_a_well_formed_incoming_request_id_is_kept(client: TestClient) -> None:
    response = client.get("/api/queue", headers={"X-Request-ID": "browser-1234abcd"})

    assert response.headers["X-Request-ID"] == "browser-1234abcd"
    assert response.json()["error"]["request_id"] == "browser-1234abcd"


def test_a_malformed_incoming_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/api/health", headers={"X-Request-ID": "bad id with spaces"})

    assert response.headers["X-Request-ID"].startswith("req_")


def test_unknown_api_routes_use_the_error_envelope(client: TestClient) -> None:
    response = client.get("/api/does-not-exist")

    assert response.status_code == 404
    error = _error(response.json()).error
    assert error.code == ErrorCode.NOT_FOUND
    assert error.request_id == response.headers["X-Request-ID"]


def test_wrong_method_uses_the_error_envelope(client: TestClient) -> None:
    response = client.post("/api/health")

    assert response.status_code == 405
    assert _error(response.json()).error.code == ErrorCode.METHOD_NOT_ALLOWED


def test_validation_errors_name_fields_without_echoing_input(probe_client: TestClient) -> None:
    response = probe_client.post(
        "/api/_probe/echo", json={"question": "private chat text", "count": "many"}
    )

    assert response.status_code == 422
    error = _error(response.json()).error
    assert error.code == ErrorCode.INVALID_REQUEST
    assert [issue.location for issue in error.field_issues] == ["body.count"]
    assert "private chat text" not in response.text
    assert "many" not in response.text


def test_domain_errors_keep_their_code_status_and_details(probe_client: TestClient) -> None:
    response = probe_client.get("/api/_probe/stale")

    assert response.status_code == 409
    error = _error(response.json()).error
    assert error.code == ErrorCode.STALE_ASSESSMENT
    assert error.details == {"expected_assessment_id": "a", "current_assessment_id": "b"}


def test_unhandled_errors_are_generic_and_traceable(
    probe_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    response = probe_client.get("/api/_probe/boom")

    assert response.status_code == 500
    error = _error(response.json()).error
    assert error.code == ErrorCode.INTERNAL_ERROR
    assert "hunter2" not in response.text
    assert response.headers["X-Request-ID"] == error.request_id
