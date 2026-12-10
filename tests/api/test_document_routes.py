from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from investigator.api.factory import create_app
from investigator.config import Settings
from investigator.documents import LocalDocumentStore
from investigator.documents.settings import MAX_UPLOAD_BYTES
from investigator.referrals import CsvReferralReader
from tests.builders import image_bytes, pdf_bytes
from tests.support import EDGE_CASES_CSV, FixtureAssessmentReader

INVOICE = pdf_bytes(["Invoice for claim CLM-9002", "Line voided and corrected"])


@pytest.fixture
def store(tmp_path: Path) -> LocalDocumentStore:
    return LocalDocumentStore(tmp_path / "documents")


@pytest.fixture
def documents_client(settings: Settings, store: LocalDocumentStore) -> Iterator[TestClient]:
    """The app with the synthetic edge-case referrals and a temporary document store."""
    app = create_app(
        settings,
        assessment_reader=FixtureAssessmentReader(),
        referral_reader=CsvReferralReader(EDGE_CASES_CSV),
        document_store=store,
    )
    with TestClient(app) as test_client:
        yield test_client


def _upload(
    client: TestClient,
    case_id: str = "C9002",
    data: bytes = INVOICE,
    name: str = "invoice.pdf",
    **form: str,
) -> dict[str, object]:
    response = client.post(
        f"/api/cases/{case_id}/documents", files={"file": (name, data)}, data=form
    )
    return {"status": response.status_code, "body": response.json()}


def test_upload_then_open_the_cited_page_without_a_model_key(documents_client: TestClient) -> None:
    created = _upload(documents_client, category="invoice", title="Corrected invoice")

    assert created["status"] == 201
    body = created["body"]
    assert isinstance(body, dict)
    assert body["duplicate"] is False
    document = body["document"]
    assert document["document_id"] == "doc-1"
    assert document["title"] == "Corrected invoice"
    assert document["category"] == "invoice"
    assert document["provenance"] == "investigator_supplied"

    detail = documents_client.get("/api/cases/C9002/documents/doc-1").json()
    assert [page["citation"]["citation_id"] for page in detail["pages"]] == [
        "D:C9002:doc-1:p1",
        "D:C9002:doc-1:p2",
    ]
    page = documents_client.get("/api/cases/C9002/documents/doc-1/pages/2")
    assert page.status_code == 200
    assert page.json()["text"] == "SYNTHETIC\nLine voided and corrected"


def test_lists_uploads_and_reports_none_as_not_supplied(documents_client: TestClient) -> None:
    empty = documents_client.get("/api/cases/C9002/documents").json()
    _upload(documents_client)
    listed = documents_client.get("/api/cases/C9002/documents").json()

    assert empty == {
        "status": "unavailable",
        "source_id": "investigator_upload",
        "data": None,
        "reason_code": "not_supplied",
    }
    assert listed["status"] == "available"
    assert [document["document_id"] for document in listed["data"]] == ["doc-1"]


def test_a_duplicate_upload_returns_the_existing_document_with_200(
    documents_client: TestClient,
) -> None:
    first = _upload(documents_client)
    second = _upload(documents_client, name="copy.pdf")

    assert second["status"] == 200
    assert isinstance(second["body"], dict)
    assert isinstance(first["body"], dict)
    assert second["body"]["duplicate"] is True
    assert second["body"]["document"] == first["body"]["document"]


@pytest.mark.parametrize(
    "path",
    [
        "/api/cases/C9001/documents/doc-1",
        "/api/cases/C9001/documents/doc-1/pages/1",
        "/api/cases/C9001/documents/doc-1/file",
    ],
)
def test_another_case_cannot_read_the_document(documents_client: TestClient, path: str) -> None:
    _upload(documents_client, case_id="C9002")

    response = documents_client.get(path)

    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Document doc-1 is not on case C9001."


def test_downloads_the_original_as_a_sandboxed_attachment(documents_client: TestClient) -> None:
    _upload(documents_client, name="Factura señal.pdf")

    response = documents_client.get("/api/cases/C9002/documents/doc-1/file")

    # A non-ASCII name gets an ASCII fallback plus the exact UTF-8 name.
    assert response.status_code == 200
    assert response.content == INVOICE
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"].startswith("sandbox")
    disposition = response.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="Factura se_al.pdf"')
    assert "filename*=UTF-8''Factura%20se%C3%B1al.pdf" in disposition


def test_warns_about_another_claim_number(documents_client: TestClient) -> None:
    body = _upload(documents_client, data=pdf_bytes(["Claim CLM-9019 statement"]))["body"]

    assert isinstance(body, dict)
    warning = body["document"]["warnings"][0]
    assert warning["code"] == "other_claim_number"
    assert warning["message"] == (
        "This document mentions CLM-9019, not this case's claim number CLM-9002. "
        "It is not used as AI evidence."
    )


def test_an_image_is_stored_but_marked_as_not_read(documents_client: TestClient) -> None:
    body = _upload(documents_client, data=image_bytes("jpg"), name="photo.jpg")["body"]

    assert isinstance(body, dict)
    document = body["document"]
    assert document["extraction_status"] == "not_extracted"
    assert document["warnings"][0]["code"] == "text_not_extracted"


@pytest.mark.parametrize(
    ("name", "data", "status", "code", "reason"),
    [
        ("macro.docx", b"PK\x03\x04", 422, "upload_rejected", "unsupported_type"),
        ("invoice.pdf", b"not really a pdf", 422, "upload_rejected", "content_mismatch"),
        ("locked.pdf", pdf_bytes(["x"], encrypted=True), 422, "upload_rejected", "encrypted"),
        ("empty.txt", b"", 422, "upload_rejected", "empty_file"),
        ("big.txt", b"a" * (MAX_UPLOAD_BYTES + 1), 413, "payload_too_large", "too_large"),
    ],
)
def test_rejects_bad_files_with_a_clear_error(
    documents_client: TestClient, name: str, data: bytes, status: int, code: str, reason: str
) -> None:
    response = documents_client.post("/api/cases/C9002/documents", files={"file": (name, data)})

    assert response.status_code == status
    error = response.json()["error"]
    assert error["code"] == code
    assert error["details"] == {"reason": reason}
    # A rejected upload must leave the case with no documents at all.
    assert documents_client.get("/api/cases/C9002/documents").json()["status"] == "unavailable"


def test_unknown_case_unknown_document_and_bad_inputs(documents_client: TestClient) -> None:
    unknown_case = documents_client.post(
        "/api/cases/C9999/documents", files={"file": ("a.pdf", INVOICE)}
    )
    unknown_document = documents_client.get("/api/cases/C9002/documents/doc-7")
    bad_id = documents_client.get("/api/cases/C9002/documents/..%2Fsecret")
    bad_category = documents_client.post(
        "/api/cases/C9002/documents",
        files={"file": ("a.pdf", INVOICE)},
        data={"category": "verdict"},
    )
    no_file = documents_client.post("/api/cases/C9002/documents")

    assert unknown_case.status_code == 404
    assert unknown_case.json()["error"]["message"] == "Case C9999 is not in the referral file."
    assert unknown_document.status_code == 404
    assert bad_id.status_code in (404, 422)
    assert bad_category.status_code == 422
    assert no_file.status_code == 422


def test_reports_a_missing_referral_file_as_unavailable(
    settings: Settings, store: LocalDocumentStore, tmp_path: Path
) -> None:
    app = create_app(
        settings,
        referral_reader=CsvReferralReader(tmp_path / "absent.csv"),
        document_store=store,
    )
    with TestClient(app) as client:
        response = client.get("/api/cases/C9002/documents")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "referrals_unavailable"


def test_uploading_does_not_change_the_case_or_its_assessment(
    documents_client: TestClient,
) -> None:
    before = documents_client.get("/api/cases/C9002").json()

    _upload(documents_client)

    assert documents_client.get("/api/cases/C9002").json() == before


def test_refuses_to_start_with_the_store_inside_the_built_ui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dist = tmp_path / "dist"
    monkeypatch.setenv("INVESTIGATOR_DOCUMENTS_DIR", str(dist / "uploads"))

    with pytest.raises(ValueError, match="public"):
        create_app(Settings(sqlite_path=tmp_path / "s.sqlite3", frontend_dist=dist))
