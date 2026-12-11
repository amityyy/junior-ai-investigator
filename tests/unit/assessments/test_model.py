from __future__ import annotations

from types import SimpleNamespace

from investigator.assessments.model import OpenAIAssessmentModel
from investigator.assessments.prompt import DraftRequest, with_feedback
from investigator.assessments.signal_guide import GuideRequest
from tests.support import StubResponses
from tests.unit.assessments.fakes import draft_for, guide_draft

ANALYSIS = (
    "signal_weighting",
    "concern_threads",
    "findings",
    "hypotheses",
    "case_for",
    "case_against",
)
DECISION = ("risk_level", "triage_call", "confidence")


def test_asks_the_model_to_reason_and_weigh_the_evidence_before_its_call() -> None:
    draft = draft_for("C9002")
    responses = StubResponses(draft.model_dump_json())
    model = OpenAIAssessmentModel(
        api_key="unused", model="test-model", client=SimpleNamespace(responses=responses)
    )
    request = DraftRequest(
        case_id="C9002", instructions="", case_evidence="{}", public_guidance="{}"
    )

    assert model.draft(request) == draft
    [sent] = responses.requests
    # GPT-5.4 models reason only when asked: their default effort is "none".
    assert sent["reasoning"]["effort"] not in (None, "none")
    # Strict structured output is written in schema order, so the analysis must come first.
    order = list(sent["text"]["format"]["schema"]["properties"])
    assert max(map(order.index, ANALYSIS)) < min(map(order.index, DECISION))


def test_a_retry_sends_the_failed_checks_apart_from_the_case_evidence() -> None:
    responses = StubResponses(draft_for("C9002").model_dump_json())
    model = OpenAIAssessmentModel(
        api_key="unused", model="test-model", client=SimpleNamespace(responses=responses)
    )
    request = DraftRequest(
        case_id="C9002", instructions="", case_evidence="{}", public_guidance="{}"
    )

    model.draft(request)
    model.draft(with_feedback(request, ["findings[0] must cite evidence"]))

    first, retry = (sent["input"][0]["content"] for sent in responses.requests)
    # Case evidence, the signal guide and public guidance are three separate inputs.
    assert [part["text"].split("\n", 1)[0] for part in first] == [
        "CASE EVIDENCE",
        "SIGNAL GUIDE",
        "PUBLIC GUIDANCE",
    ]
    assert retry[:3] == first
    assert retry[3]["text"].startswith("CODE CHECK FEEDBACK")
    assert "- findings[0] must cite evidence" in retry[3]["text"]


def test_the_signal_guide_names_only_the_ten_signals() -> None:
    responses = StubResponses(guide_draft().model_dump_json())
    model = OpenAIAssessmentModel(
        api_key="unused", model="test-model", client=SimpleNamespace(responses=responses)
    )

    model.guide(GuideRequest(instructions="", facts="{}", notes="No investigator notes yet."))

    [sent] = responses.requests
    schema = sent["text"]["format"]["schema"]
    names = schema["$defs"]["GuideSignalDraft"]["properties"]["signal"]["enum"]
    assert len(names) == 10
    assert "weekly_visit_frequency" in names
    assert sent["text"]["format"]["name"] == "signal_guide"
