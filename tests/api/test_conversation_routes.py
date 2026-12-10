from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from investigator.api.factory import create_app
from investigator.config import Settings
from investigator.documents import LocalDocumentStore
from investigator.referrals import CsvReferralReader
from tests.support import EDGE_CASES_CSV
from tests.unit.assessments.fakes import FakeModel, draft_for
from tests.unit.conversation.conftest import FakeChatModel, World, reply, world

__all__ = ["world"]  # the shared fixture


def _client(world: World, tmp_path: Path, **models: object) -> TestClient:
    app = create_app(
        Settings(sqlite_path=world.db, frontend_dist=tmp_path / "no-dist"),
        referral_reader=CsvReferralReader(EDGE_CASES_CSV),
        document_store=LocalDocumentStore(tmp_path / "documents"),
        conversation_service=world.service(**models),
    )
    return TestClient(app)


def test_chat_and_reassess_over_http(world: World, tmp_path: Path) -> None:
    chat = FakeChatModel(reply("E:C9002:duplicate_service_billed"))
    with _client(world, tmp_path, chat=chat, assessor=FakeModel(draft_for("C9002"))) as client:
        sent = client.post(
            "/api/cases/C9002/chat", json={"message": "Why?", "assessment_id": world.v1}
        )
        created = client.post(
            "/api/cases/C9002/reassessments", json={"expected_assessment_id": world.v1}
        )
        stale = client.post(
            "/api/cases/C9002/reassessments", json={"expected_assessment_id": world.v1}
        )
        thread = client.get("/api/cases/C9002/chat").json()

    assert sent.status_code == 200
    assert created.status_code == 201
    assert stale.status_code == 409
    assert (
        stale.json()["error"]["details"]["current_assessment_id"]
        == created.json()["current"]["ref"]["assessment_id"]
    )
    assert [m["role"] for m in thread["messages"]] == ["investigator", "assistant", "marker"]


def test_errors_say_what_is_missing(world: World, tmp_path: Path) -> None:
    with _client(world, tmp_path) as client:
        no_model = client.post(
            "/api/cases/C9002/chat", json={"message": "Why?", "assessment_id": world.v1}
        )
        wrong_case = client.post(
            "/api/cases/C9010/chat", json={"message": "Why?", "assessment_id": world.v1}
        )
        unknown = client.get("/api/cases/C9999/chat")

    assert (no_model.status_code, no_model.json()["error"]["code"]) == (503, "live_ai_unavailable")
    assert wrong_case.status_code == 404
    assert unknown.status_code == 404
