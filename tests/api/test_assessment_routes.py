from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from investigator.api.factory import create_app
from investigator.assessments.prompt import DraftRequest
from investigator.assessments.store import AssessmentStore
from investigator.config import Settings
from investigator.contracts.assessment_detail import AssessmentDraft, ThreadStrength
from investigator.contracts.assessments import Confidence, RiskLevel
from investigator.documents import LocalDocumentStore
from investigator.referrals import CsvReferralReader, load_referral_csv
from investigator.rules import evaluate_batch
from investigator.storage.sqlite import migrate
from tests.builders import pdf_bytes
from tests.support import EDGE_CASES_CSV
from tests.unit.assessments.conftest import make_triage
from tests.unit.assessments.fakes import PASSAGE, FakeKnowledge, FakeModel, draft_for, model_error


def _scripted(request: DraftRequest) -> AssessmentDraft:
    # A real-looking draft for C9002 only; every other case gets the rules-only fallback.
    if request.case_id == "C9002":
        return draft_for("C9002")
    raise model_error()


@pytest.fixture
def assessment_id(settings: Settings) -> str:
    referrals = load_referral_csv(EDGE_CASES_CSV)
    batch = make_triage(FakeModel(_scripted), FakeKnowledge()).run(evaluate_batch(referrals))
    migrate(settings.sqlite_path)
    AssessmentStore(settings.sqlite_path).save_batch(
        batch.info, batch.records, referral_fingerprint=referrals.fingerprint, guide=batch.guide
    )
    return next(
        r.summary.ref.assessment_id for r in batch.records if r.summary.ref.case_id == "C9002"
    )


def _client(settings: Settings, tmp_path: Path, csv: Path) -> TestClient:
    app = create_app(
        settings,
        referral_reader=CsvReferralReader(csv),
        document_store=LocalDocumentStore(tmp_path / "documents"),
    )
    return TestClient(app)


@pytest.fixture
def loaded(settings: Settings, tmp_path: Path, assessment_id: str) -> Iterator[TestClient]:
    with _client(settings, tmp_path, EDGE_CASES_CSV) as client:
        yield client


def test_serves_the_saved_queue_without_calling_a_model(loaded: TestClient) -> None:
    queue = loaded.get("/api/queue").json()

    assert queue["batch"]["provenance"] == "generated"
    assert (queue["batch"]["ai_draft_count"], queue["batch"]["rules_only_fallback_count"]) == (
        1,
        18,
    )
    assert len(queue["items"]) == 19
    assert {item["case_id"] for item in queue["items"][:2]} == {"C9002", "C9010"}
    assert sum(count["count"] for count in queue["lane_counts"]) == 19
    assert loaded.get("/api/runtime").json()["assessments"]["status"] == "available"


def test_within_a_risk_level_the_stronger_reading_leads(settings: Settings, tmp_path: Path) -> None:
    # Both drafts are Moderate with a moderate thread; C9002's call rests on two signals and
    # C9003's on one, so C9002 leads. Rules-only fallbacks have no threads and come last.
    moderate_thread = (
        draft_for("C9002")
        .concern_threads[0]
        .model_copy(update={"strength": ThreadStrength.MODERATE})
    )

    def scripted(request: DraftRequest) -> AssessmentDraft:
        if request.case_id == "C9002":
            return draft_for(
                "C9002",
                risk_level=RiskLevel.MODERATE,
                confidence=Confidence.HIGH,
                concern_threads=[moderate_thread],
            )
        if request.case_id == "C9003":
            base = draft_for("C9003")
            thread = moderate_thread.model_copy(
                update={
                    "signals": ["duplicate_service_billed"],
                    "evidence_ids": ["E:C9003:duplicate_service_billed"],
                }
            )
            return base.model_copy(
                update={
                    "risk_level": RiskLevel.MODERATE,
                    "signal_weighting": base.signal_weighting[:1],
                    "concern_threads": [thread],
                }
            )
        raise model_error()

    referrals = load_referral_csv(EDGE_CASES_CSV)
    batch = make_triage(FakeModel(scripted), FakeKnowledge()).run(evaluate_batch(referrals))
    migrate(settings.sqlite_path)
    AssessmentStore(settings.sqlite_path).save_batch(
        batch.info, batch.records, referral_fingerprint=referrals.fingerprint, guide=batch.guide
    )
    with _client(settings, tmp_path, EDGE_CASES_CSV) as client:
        items = client.get("/api/queue").json()["items"]
        guide = client.get("/api/signal-guide").json()

    moderate = [i["case_id"] for i in items if i["assessment"]["risk_level"] == "moderate"]
    assert moderate[:2] == ["C9002", "C9003"]
    # Each row shows how the AI used a signal and where its value sits; never a cutoff.
    row = next(i for i in items if i["case_id"] == "C9002")
    visits = next(s for s in row["signals"] if s["field"] == "weekly_visit_frequency")
    assert visits["ai_use"] == "supports"
    assert visits["context"]["kind"] == "number"
    assert "level" not in visits
    assert "watch_at" not in visits
    assert guide["guide"]["guide_id"] == batch.guide.guide_id


def test_case_detail_reports_current_sources(loaded: TestClient) -> None:
    before = {s["source_id"]: s for s in loaded.get("/api/cases/C9002").json()["sources"]}
    loaded.post("/api/cases/C9002/documents", files={"file": ("a.pdf", pdf_bytes(["Invoice"]))})
    after = {s["source_id"]: s for s in loaded.get("/api/cases/C9002").json()["sources"]}

    assert before["public_guidance"]["status"] == "available"
    assert before["investigator_upload"]["reason_code"] == "not_supplied"
    assert before["payments"]["reason_code"] == "not_connected"
    assert after["investigator_upload"]["status"] == "available"


def test_opens_a_saved_assessment_only_on_its_own_case(
    loaded: TestClient, assessment_id: str
) -> None:
    detail = loaded.get(f"/api/cases/C9002/assessments/{assessment_id}")
    other = loaded.get(f"/api/cases/C9001/assessments/{assessment_id}")

    assert detail.status_code == 200
    assert detail.json()["assessment"]["draft"]["risk_level"] == "high"
    assert other.status_code == 404


def test_resolves_e_d_and_k_citations_for_this_case_only(loaded: TestClient) -> None:
    loaded.post("/api/cases/C9002/documents", files={"file": ("a.pdf", pdf_bytes(["Invoice"]))})

    def resolve(case_id: str, citation_id: str) -> tuple[int, Any]:
        response = loaded.get(f"/api/cases/{case_id}/citations/{citation_id}")
        return response.status_code, response.json()

    status, evidence = resolve("C9002", "E:C9002:weekly_visit_frequency")
    assert status == 200
    assert evidence["evidence"]["value"] == 10
    assert resolve("C9002", PASSAGE.citation_id)[1]["passage"]["passage_id"] == PASSAGE.passage_id
    assert resolve("C9002", "D:C9002:doc-1:p1")[1]["document_page"]["text"] == "SYNTHETIC\nInvoice"
    # Another case's evidence, a passage never retrieved for this case, and junk all return 404.
    assert resolve("C9002", "E:C9001:weekly_visit_frequency")[0] == 404
    assert resolve("C9002", "K:never-retrieved")[0] == 404
    assert resolve("C9002", "not-a-citation")[0] == 404


def test_a_batch_that_no_longer_matches_the_referral_file_is_not_shown(
    settings: Settings, tmp_path: Path, assessment_id: str
) -> None:
    changed = tmp_path / "changed.csv"
    changed.write_bytes(EDGE_CASES_CSV.read_bytes().replace(b"CLM-9001", b"CLM-9001X"))

    with _client(settings, tmp_path, changed) as client:
        queue = client.get("/api/queue")
        runtime = client.get("/api/runtime").json()

    assert queue.status_code == 503
    assert queue.json()["error"]["code"] == "assessments_not_ready"
    assert runtime["assessments"]["reason_code"] == "stale_batch"


def test_an_investigator_note_on_the_signal_guide_is_kept_for_the_next_guide(
    loaded: TestClient,
) -> None:
    guide_id = loaded.get("/api/signal-guide").json()["guide"]["guide_id"]

    saved = loaded.post(
        "/api/signal-guide/notes",
        json={
            "guide_id": guide_id,
            "signal": "member_provider_distance_miles",
            "text": "Distance is the agency office here.",
        },
    )
    stale = loaded.post(
        "/api/signal-guide/notes",
        json={"guide_id": "guide_000000000000", "signal": None, "text": "Older guide."},
    )
    unknown = loaded.post(
        "/api/signal-guide/notes", json={"guide_id": guide_id, "signal": "state", "text": "x y z"}
    )

    assert saved.status_code == 201
    assert saved.json()["author"] == "Local investigator"
    assert stale.status_code == 409
    assert stale.json()["error"]["details"]["current_guide_id"] == guide_id
    assert unknown.status_code == 422
    notes = loaded.get("/api/signal-guide").json()["notes"]
    assert [n["signal"] for n in notes] == ["member_provider_distance_miles"]
