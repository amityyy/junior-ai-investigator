from __future__ import annotations

import re
from typing import Any

from fastapi.testclient import TestClient

FOUNDATION_PATHS = {"/api/health", "/api/runtime", "/api/queue", "/api/cases/{case_id}"}
DOCUMENT_PATHS = {
    "/api/cases/{case_id}/documents",
    "/api/cases/{case_id}/documents/{document_id}",
    "/api/cases/{case_id}/documents/{document_id}/pages/{page_number}",
    "/api/cases/{case_id}/documents/{document_id}/file",
}


def _openapi(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/openapi.json")
    assert response.status_code == 200
    document: dict[str, Any] = response.json()
    return document


def test_publishes_the_foundation_and_feature_endpoints(client: TestClient) -> None:
    paths = set(_openapi(client)["paths"])

    # Feature PRs add paths; none may drop or rename one the frontend already uses.
    assert paths >= FOUNDATION_PATHS
    assert paths >= DOCUMENT_PATHS


def test_operation_ids_are_readable_and_unique(client: TestClient) -> None:
    operations = [
        operation["operationId"]
        for path in _openapi(client)["paths"].values()
        for operation in path.values()
    ]

    assert len(operations) == len(set(operations))
    assert all(re.fullmatch(r"[a-z][a-z0-9_]*", name) for name in operations), operations
    assert {"get_case", "get_health", "get_queue", "get_runtime"} <= set(operations)


def test_every_documented_error_uses_the_envelope(client: TestClient) -> None:
    for path in _openapi(client)["paths"].values():
        for operation in path.values():
            for status, response in operation["responses"].items():
                if status.startswith(("4", "5")):
                    schema = response["content"]["application/json"]["schema"]
                    assert schema == {"$ref": "#/components/schemas/ErrorEnvelope"}


def test_response_fields_are_required_so_generated_types_are_not_optional(
    client: TestClient,
) -> None:
    schemas = _openapi(client)["components"]["schemas"]

    assert "reason_code" in schemas["SourceAvailability"]["required"]
    assert "holds" in schemas["QueueItem"]["required"]


def test_static_frontend_route_is_not_part_of_the_contract(client: TestClient) -> None:
    assert all(path.startswith("/api/") for path in _openapi(client)["paths"])
