from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from investigator.api.factory import create_app
from investigator.config import Settings
from investigator.conversation import review_context_from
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
        history = client.get("/api/cases/C9002/assessment-versions").json()

    assert sent.status_code == 200
    assert created.status_code == 201
    assert stale.status_code == 409
    assert (
        stale.json()["error"]["details"]["current_assessment_id"]
        == created.json()["current"]["ref"]["assessment_id"]
    )
    assert [m["role"] for m in thread["messages"]] == ["investigator", "assistant", "marker"]
    assert [v["ref"]["version"] for v in history["versions"]] == [1, 2]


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


def test_reassessment_weighs_the_review_without_changing_it(world: World, tmp_path: Path) -> None:
    assessor = FakeModel(draft_for("C9002"))
    with _client(world, tmp_path) as client:
        review = client.app.state.review_service
        client.app.state.conversation_service = world.service(
            assessor=assessor, review_context=review_context_from(review.review)
        )
        finding = client.get(f"/api/cases/C9002/assessments/{world.v1}").json()["assessment"][
            "findings"
        ][0]["finding_id"]
        rejected = client.post(
            f"/api/cases/C9002/findings/{finding}/decision",
            json={
                "expected_assessment_id": world.v1,
                "verdict": "rejected",
                "reason": "Visits match the plan.",
            },
        )
        before = client.get("/api/cases/C9002/review").json()["review_status"]
        created = client.post(
            "/api/cases/C9002/reassessments", json={"expected_assessment_id": world.v1}
        )
        after = client.get("/api/cases/C9002/review").json()

    assert (rejected.status_code, created.status_code) == (201, 201)
    assert "rejected" in assessor.requests[0].instructions
    assert "Visits match the plan." in assessor.requests[0].instructions
    assert after["review_status"] == before
    assert after["current_assessment_id"] == created.json()["current"]["ref"]["assessment_id"]
