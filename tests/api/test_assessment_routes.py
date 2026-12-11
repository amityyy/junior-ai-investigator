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
from investigator.contracts.assessment_detail import AssessmentDraft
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
        batch.info, batch.records, referral_fingerprint=referrals.fingerprint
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


def test_an_ai_rules_disagreement_leads_its_risk_level(settings: Settings, tmp_path: Path) -> None:
    # The rules rate C9002 High; a Moderate draft disagrees, so it leads the Moderates. The rest
    # follow by how many signals the checklist flags, fullest pattern first.
    def scripted(request: DraftRequest) -> AssessmentDraft:
        if request.case_id == "C9002":
            return draft_for("C9002", risk_level=RiskLevel.MODERATE, confidence=Confidence.HIGH)
        raise model_error()

    referrals = load_referral_csv(EDGE_CASES_CSV)
    batch = make_triage(FakeModel(scripted), FakeKnowledge()).run(evaluate_batch(referrals))
    migrate(settings.sqlite_path)
    AssessmentStore(settings.sqlite_path).save_batch(
        batch.info, batch.records, referral_fingerprint=referrals.fingerprint
    )
    with _client(settings, tmp_path, EDGE_CASES_CSV) as client:
        items = client.get("/api/queue").json()["items"]

    moderate = [i for i in items if i["assessment"]["risk_level"] == "moderate"]
    assert moderate[0]["case_id"] == "C9002"
    flagged = [sum(s["level"] == "elevated" for s in item["signals"]) for item in moderate[1:]]
    assert len(flagged) > 1
    assert flagged == sorted(flagged, reverse=True)
    assert flagged[0] > flagged[-1]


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
