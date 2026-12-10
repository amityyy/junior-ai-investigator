from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from investigator.api.factory import create_app
from investigator.config import Settings
from investigator.contracts import RuntimeInfo
from tests.support import load_example


def test_health_is_ok_without_a_model_key(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_runtime_matches_the_documented_not_ready_state(client: TestClient) -> None:
    response = client.get("/api/runtime")

    assert response.status_code == 200
    body = response.json()
    RuntimeInfo.model_validate(body)
    expected = load_example("runtime.not-ready.json")
    assert body["live_ai"] == expected["live_ai"]
    assert body["assessments"] == expected["assessments"]


def test_runtime_reports_live_ai_without_exposing_the_key(tmp_path: Path) -> None:
    settings = Settings.from_env(
        {
            "OPENAI_API_KEY": "sk-never-send-this",
            "OPENAI_MODEL": "model-x",
            "INVESTIGATOR_SQLITE_PATH": str(tmp_path / "s.sqlite3"),
            "INVESTIGATOR_FRONTEND_DIST": str(tmp_path / "none"),
        }
    )
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/runtime")

    assert response.json()["live_ai"] == {"enabled": True, "model": "model-x", "reason_code": None}
    assert "sk-never-send-this" not in response.text


def test_runtime_shows_a_loaded_fixture_batch_as_a_fixture(fixture_client: TestClient) -> None:
    assessments = fixture_client.get("/api/runtime").json()["assessments"]

    assert assessments["status"] == "available"
    assert assessments["data"]["provenance"] == "fixture"


def test_startup_creates_the_local_database(client: TestClient, settings: Settings) -> None:
    assert settings.sqlite_path.is_file()
