from __future__ import annotations

from types import SimpleNamespace

from investigator.assessments.model import OpenAIAssessmentModel
from investigator.assessments.prompt import DraftRequest, with_feedback
from tests.support import StubResponses
from tests.unit.assessments.fakes import draft_for

ANALYSIS = ("signal_weighting", "findings", "hypotheses", "case_for", "case_against")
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
    assert len(first) == 2
    assert retry[:2] == first
    assert retry[2]["text"].startswith("CODE CHECK FEEDBACK")
    assert "- findings[0] must cite evidence" in retry[2]["text"]
