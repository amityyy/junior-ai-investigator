"""Every example in contracts/examples must validate against its contract."""

from __future__ import annotations

import json

import pytest
from pydantic import BaseModel

from investigator.contracts import (
    AssessmentDetail,
    BatchProvenance,
    CaseDetail,
    CaseDocumentDetail,
    CaseDocumentsRead,
    CaseReview,
    CitationResolution,
    DispositionRecord,
    DocumentPage,
    DocumentUploadResult,
    ErrorEnvelope,
    FindingDecision,
    QueueResponse,
    RecordsRequestDraft,
    RuntimeInfo,
)
from tests.support import EXAMPLES_DIR, load_example

EXAMPLE_CONTRACTS: dict[str, type[BaseModel]] = {
    "runtime.not-ready.json": RuntimeInfo,
    "runtime.fixture.json": RuntimeInfo,
    "queue.fixture.json": QueueResponse,
    "case-detail.fixture.json": CaseDetail,
    "error.stale-assessment.json": ErrorEnvelope,
    "documents.not-supplied.json": CaseDocumentsRead,
    "document-upload.created.json": DocumentUploadResult,
    "document-detail.partial-text.json": CaseDocumentDetail,
    "document-page.extracted.json": DocumentPage,
    "case-review.awaiting-evidence.json": CaseReview,
    "disposition.quick-close.json": DispositionRecord,
    "finding-decision.rejected.json": FindingDecision,
    "records-request.template.json": RecordsRequestDraft,
    "error.review-blocked.json": ErrorEnvelope,
    "assessment-detail.fixture.json": AssessmentDetail,
    "citation.public-passage.json": CitationResolution,
}


def test_every_example_file_is_registered() -> None:
    on_disk = {path.name for path in EXAMPLES_DIR.glob("*.json")}

    assert on_disk == set(EXAMPLE_CONTRACTS)


@pytest.mark.parametrize(("name", "model"), sorted(EXAMPLE_CONTRACTS.items()))
def test_example_matches_its_contract_exactly(name: str, model: type[BaseModel]) -> None:
    raw = load_example(name)

    parsed = model.model_validate(raw)

    # Round-tripping must reproduce the file, so examples list every field the API returns.
    assert json.loads(parsed.model_dump_json()) == raw


@pytest.mark.parametrize("name", sorted(n for n in EXAMPLE_CONTRACTS if ".fixture." in n))
def test_fixtures_are_labelled_as_fixtures(name: str) -> None:
    text = (EXAMPLES_DIR / name).read_text(encoding="utf-8")
    raw = json.loads(text)
    batch = raw.get("batch") or raw["assessments"]["data"]

    assert batch["provenance"] == BatchProvenance.FIXTURE
    assert batch["model"] is None
    assert '"C1' not in text, "fixtures use C9xxx IDs so they cannot be mistaken for real cases"
