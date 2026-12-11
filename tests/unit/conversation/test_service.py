from __future__ import annotations

import json
import sqlite3

import pytest

from investigator.assessments.reader import AssessmentNotFoundError
from investigator.config import Settings
from investigator.contracts.citations import CitationKind
from investigator.contracts.conversation import ChatRequest, MessageRole, ReplyDraft, ReplyKind
from investigator.conversation import (
    ChatStore,
    ConversationFailedError,
    LiveAIUnavailableError,
    StaleAssessmentError,
)
from investigator.conversation.tools import ToolBox
from investigator.documents import DocumentNotFoundError, UploadedFile
from tests.builders import pdf_bytes
from tests.support import EventLog
from tests.unit.assessments.fakes import FakeModel, draft_for, model_error
from tests.unit.conversation.conftest import FakeChatModel, World, reply

DUPLICATE = "E:C9002:duplicate_service_billed"


def _ask(world: World, chat: FakeChatModel, assessment_id: str | None = None, **body: object):
    request = ChatRequest(message="Why High?", assessment_id=assessment_id or world.v1, **body)
    return world.service(chat).ask("C9002", request)


def test_a_checked_reply_is_saved_with_its_question(world: World, log_events: EventLog) -> None:
    turn = _ask(world, FakeChatModel(reply(DUPLICATE)))

    assert (turn.question.message_id, turn.reply.message_id) == ("msg-1", "msg-2")
    assert turn.reply.citations[0].label.startswith("Duplicate")
    thread = world.service().thread("C9002", Settings().live_ai_status())
    assert [m.role for m in thread.messages] == [MessageRole.INVESTIGATOR, MessageRole.ASSISTANT]
    logged = log_events.one("conversation.turn_completed")
    assert (logged["case_id"], logged["assessment_id"], logged["attempts"]) == (
        "C9002",
        world.v1,
        1,
    )
    assert logged["citation_kinds"] == ["E"]
    # The investigator's question and the AI's answer stay in the thread, not the logs.
    assert "Why High?" not in json.dumps(log_events.events())


@pytest.mark.parametrize(
    "bad",
    [
        reply("E:C9010:duplicate_service_billed"),  # another case
        reply("E:C9002:not_a_field"),  # not in the assessment and never read
        reply("K:test-compare-lines", kind=ReplyKind.UPDATED_VIEW),  # guidance cannot change facts
        reply(DUPLICATE).model_copy(update={"message": "This provider committed fraud."}),
    ],
)
def test_a_rejected_reply_is_retried_then_nothing_is_saved(
    world: World, bad: object, log_events: EventLog
) -> None:
    chat = FakeChatModel(bad)

    with pytest.raises(ConversationFailedError):
        _ask(world, chat)

    assert len(chat.inputs) == 2
    # The retry is told what the checks rejected; the first attempt carries no feedback.
    assert "CODE CHECK FEEDBACK" not in json.dumps(chat.inputs[0])
    assert "CODE CHECK FEEDBACK" in json.dumps(chat.inputs[1])
    assert world.service().thread("C9002", Settings().live_ai_status()).messages == []
    assert len(log_events.events("conversation.attempt_failed")) == 2
    failed = log_events.one("conversation.turn_failed")
    assert (failed["reason"], failed["attempts"]) == ("invalid_model_output", 2)
    assert "committed fraud" not in json.dumps(log_events.events())


def test_ids_from_another_case_are_not_found(world: World) -> None:
    other = world.assessments.case_records(world.assessments.current_batch().info.batch_id, "C9010")
    with pytest.raises(AssessmentNotFoundError):
        _ask(world, FakeChatModel(reply(DUPLICATE)), other[0].summary.ref.assessment_id)
    document_id = world.upload_invoice("C9010")
    with pytest.raises(DocumentNotFoundError):
        _ask(world, FakeChatModel(reply(DUPLICATE)), document_ids=[document_id])


def test_without_a_model_the_thread_stays_readable(world: World) -> None:
    with pytest.raises(LiveAIUnavailableError):
        world.service().ask("C9002", ChatRequest(message="Why?", assessment_id=world.v1))
    assert world.service().thread("C9002", Settings().live_ai_status()).messages == []


def test_tools_read_pages_and_report_unconnected_sources(world: World) -> None:
    document_id = world.upload_invoice()
    seen: dict[str, dict[str, object]] = {}

    def turn(tools: ToolBox):
        seen["page"] = json.loads(
            tools.run(
                "get_case_source",
                json.dumps({"kind": "documents", "document_id": document_id, "page": 1}),
            )
        )
        seen["payments"] = json.loads(
            tools.run("get_case_source", '{"kind": "payments", "document_id": null, "page": null}')
        )
        seen["search"] = json.loads(tools.run("search_domain_knowledge", '{"query": "claim 9002"}'))
        return reply(str(seen["page"]["id"]), kind=ReplyKind.UPDATED_VIEW)

    turn_result = _ask(world, FakeChatModel(turn))

    assert seen["payments"]["records"] is None
    assert "error" in seen["search"]  # IDs and numbers never leave in a guidance query
    [citation] = turn_result.reply.citations
    assert citation.kind is CitationKind.DOCUMENT
    assert citation.label.endswith("(investigator-supplied)")
    assert {"payments", "documents", "public_guidance"} <= {
        s.kind.value for s in turn_result.reply.sources_checked
    }


def test_reassess_adds_a_version_and_the_old_one_stays_askable(
    world: World, log_events: EventLog
) -> None:
    document_id = world.upload_invoice()
    page_id = f"D:C9002:{document_id}:p1"
    draft = draft_for("C9002")
    finding = draft.findings[0].model_copy(update={"evidence_ids": [page_id]})
    service = world.service(
        FakeChatModel(reply(DUPLICATE)), FakeModel(draft.model_copy(update={"findings": [finding]}))
    )

    with pytest.raises(StaleAssessmentError):
        service.reassess("C9002", "not-the-current-id")
    result = service.reassess("C9002", world.v1)

    assert (result.previous.ref.version, result.current.ref.version) == (1, 2)
    assert result.marker.role is MessageRole.MARKER
    assert _ask(world, FakeChatModel(reply(DUPLICATE))).reply.assessment_id == world.v1
    with pytest.raises(StaleAssessmentError) as stale:
        service.reassess("C9002", world.v1)
    assert stale.value.current_assessment_id == result.current.ref.assessment_id
    reassessed = log_events.one("assessment.reassessed")
    assert (reassessed["previous_assessment_id"], reassessed["version"]) == (world.v1, 2)
    assert reassessed["document_pages"] == 1
    stale_events = log_events.events("assessment.reassess_stale")
    assert [e["expected_assessment_id"] for e in stale_events] == ["not-the-current-id", world.v1]
    # Asking about v1 after v2 exists is logged as a question about an older version.
    asked = log_events.one("conversation.turn_completed")
    assert (asked["assessment_id"], asked["is_current_version"]) == (world.v1, False)


@pytest.mark.parametrize(
    ("text", "excluded"),
    [
        ("Invoice for claim CLM-9019.", True),
        ("Invoice for CLM-9002 with a correction referencing CLM-9019.", False),
    ],
)
def test_only_wrong_claim_uploads_are_excluded_from_ai_evidence(
    world: World, text: str, excluded: bool
) -> None:
    upload = world.documents.upload("C9002", UploadedFile(pdf_bytes([text]), "invoice.pdf", None))
    document_id = upload.document.document_id
    page = world.documents.read_page("C9002", document_id, 1)
    assert page.text is not None
    assert text in page.text

    def turn(tools: ToolBox) -> ReplyDraft:
        page_data = json.loads(
            tools.run(
                "get_case_source",
                json.dumps({"kind": "documents", "document_id": document_id, "page": 1}),
            )
        )
        if excluded:
            assert page_data == {"status": "unavailable", "reason": "claim_number_mismatch"}
            return reply(kind=ReplyKind.NOT_AVAILABLE)
        assert page_data["id"] == page.citation.citation_id
        return reply(page.citation.citation_id, kind=ReplyKind.UPDATED_VIEW)

    _ask(world, FakeChatModel(turn))
    assessor = FakeModel(draft_for("C9002"))
    world.service(assessor=assessor).reassess("C9002", world.v1)
    case_evidence = json.loads(assessor.requests[0].case_evidence)
    uploaded_ids = {page["id"] for page in case_evidence.get("uploaded_documents", [])}

    assert (page.citation.citation_id in uploaded_ids) is not excluded
    assert (page.citation.citation_id in assessor.requests[0].evidence_ids) is not excluded


def test_a_failed_reassessment_keeps_the_current_version(world: World) -> None:
    service = world.service(assessor=FakeModel(model_error()))

    with pytest.raises(ConversationFailedError):
        service.reassess("C9002", world.v1)

    batch_id = world.assessments.current_batch().info.batch_id
    assert len(world.assessments.case_records(batch_id, "C9002")) == 1
    assert world.service().thread("C9002", Settings().live_ai_status()).messages == []


def test_version_and_marker_roll_back_together(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_marker(*args: object, **kwargs: object) -> None:
        raise sqlite3.OperationalError("could not save marker")

    monkeypatch.setattr(ChatStore, "append_in_transaction", fail_marker)
    service = world.service(assessor=FakeModel(draft_for("C9002")))

    with pytest.raises(sqlite3.OperationalError, match="could not save marker"):
        service.reassess("C9002", world.v1)

    assert [v.ref.assessment_id for v in service.history("C9002").versions] == [world.v1]
    assert service.thread("C9002", Settings().live_ai_status()).messages == []
