from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from fastapi.testclient import TestClient

from investigator.api.factory import create_app
from investigator.assessments.prompt import DraftRequest
from investigator.config import Settings
from investigator.contracts.assessment_detail import AssessmentDraft
from investigator.contracts.conversation import ReplyDraft
from investigator.conversation import review_context_from
from investigator.conversation.tools import ToolBox
from investigator.documents import LocalDocumentStore
from investigator.referrals import CsvReferralReader
from tests.support import EDGE_CASES_CSV
from tests.unit.assessments.fakes import PASSAGE, FakeKnowledge, FakeModel, draft_for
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


def test_overlapping_reassessments_save_one_version_and_return_a_conflict(
    world: World, tmp_path: Path
) -> None:
    barrier = Barrier(2, timeout=5)

    def draft(request: DraftRequest) -> AssessmentDraft:
        barrier.wait()
        return draft_for(request.case_id)

    with (
        _client(world, tmp_path, assessor=FakeModel(draft)) as client,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        futures = [
            pool.submit(
                client.post,
                "/api/cases/C9002/reassessments",
                json={"expected_assessment_id": world.v1},
            )
            for _ in range(2)
        ]
        created, stale = sorted(
            (future.result(timeout=10) for future in futures), key=lambda r: r.status_code
        )
        thread = client.get("/api/cases/C9002/chat").json()
        history = client.get("/api/cases/C9002/assessment-versions").json()

    assert (created.status_code, stale.status_code) == (201, 409)
    assert stale.json()["error"]["code"] == "stale_assessment"
    current = created.json()["current"]["ref"]["assessment_id"]
    assert stale.json()["error"]["details"]["current_assessment_id"] == current
    assert [v["ref"]["assessment_id"] for v in history["versions"]] == [world.v1, current]
    assert thread["messages"] == [created.json()["marker"]]


def test_quick_review_move_preserves_a_later_priority_lane(world: World, tmp_path: Path) -> None:
    case_id = "C9001"
    draft = draft_for(case_id)
    finding = draft.findings[0].model_copy(update={"text": "Check the billed lines and visits."})
    assessor = FakeModel(draft.model_copy(update={"findings": [finding]}))
    path = f"/api/cases/{case_id}"

    with _client(world, tmp_path, assessor=assessor) as client:
        case = client.get(path).json()
        assert case["lane"] == "quick_review"
        expected = case["current_assessment"]["ref"]["assessment_id"]
        request = {"expected_assessment_id": expected}
        moved = client.post(f"{path}/lane-override", json={**request, "reason": "Check the logs."})
        assert moved.status_code == 201
        assert client.get(path).json()["lane"] == "verify_next"
        reassessed = client.post(f"{path}/reassessments", json=request)
        assert reassessed.status_code == 201
        case = client.get(path).json()
        queue = client.get("/api/queue").json()

    assert case["current_assessment"]["risk_level"] == "high"
    assert case["lane"] == "priority_review"
    item = next(item for item in queue["items"] if item["case_id"] == case_id)
    assert item["lane"] == "priority_review"


def test_new_chat_guidance_remains_citable_only_on_this_case(world: World, tmp_path: Path) -> None:
    passage = PASSAGE.model_copy(
        update={"passage_id": "test-chat-only", "citation_id": "K:test-chat-only"}
    )

    def turn(tools: ToolBox) -> ReplyDraft:
        result = json.loads(
            tools.run("search_domain_knowledge", '{"query":"reconcile billed service lines"}')
        )
        return reply(result["passages"][0]["id"])

    path = "/api/cases/C9002"
    with _client(
        world, tmp_path, chat=FakeChatModel(turn), knowledge=FakeKnowledge(passage=passage)
    ) as client:
        assert client.get(f"{path}/citations/{passage.citation_id}").status_code == 404
        sent = client.post(f"{path}/chat", json={"message": "Why?", "assessment_id": world.v1})
        assert sent.status_code == 200

    with _client(world, tmp_path) as client:
        opened = client.get(f"{path}/citations/{passage.citation_id}")
        other_case = client.get(f"/api/cases/C9010/citations/{passage.citation_id}")

    assert opened.status_code == 200
    assert opened.json()["passage"] == passage.model_dump(mode="json")
    assert other_case.status_code == 404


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
