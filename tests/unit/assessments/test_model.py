from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx2
import openai
import pytest

from investigator.assessments.model import FallbackReason, ModelCallError, OpenAIAssessmentModel
from investigator.assessments.prompt import DraftRequest
from investigator.assessments.schema import constrained_schema
from investigator.cli import main
from tests.unit.assessments.fakes import draft_for

REQUEST = DraftRequest(
    case_id="C9002",
    instructions="i",
    case_evidence="{}",
    public_guidance="{}",
    evidence_ids=("E:C9002:duplicate_service_billed",),
    passage_ids=("K:test-compare-lines",),
)


def _model(create: Any) -> OpenAIAssessmentModel:
    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    return OpenAIAssessmentModel(api_key="unused", model="test-model", client=client)  # type: ignore[arg-type]


def _response(text: str, status: str = "completed", reason: str | None = None) -> Any:
    details = SimpleNamespace(reason=reason) if reason else None
    return SimpleNamespace(output_text=text, status=status, incomplete_details=details)


def test_sends_a_schema_limited_to_this_cases_ids() -> None:
    sent: dict[str, Any] = {}

    def create(**kwargs: Any) -> Any:
        sent.update(kwargs)
        return _response(draft_for("C9002").model_dump_json())

    draft = _model(create).draft(REQUEST)

    defs = sent["text"]["format"]["schema"]["$defs"]
    assert defs["DraftFinding"]["properties"]["evidence_ids"]["items"]["enum"] == [
        "E:C9002:duplicate_service_billed"
    ]
    assert defs["DraftGuidanceLink"]["properties"]["passage_id"]["enum"] == ["K:test-compare-lines"]
    assert sent["store"] is False
    assert draft.risk_level.value == "high"


def test_maps_provider_failures_to_fallback_reasons() -> None:
    def timeout(**_: Any) -> None:
        raise openai.APITimeoutError(request=httpx2.Request("POST", "https://example.org"))

    outcomes = []
    for create in (
        timeout,
        lambda **_: _response("", status="incomplete", reason="max_output_tokens"),
        lambda **_: _response("", status="incomplete", reason="content_filter"),
        lambda **_: _response('{"not": "a draft"}'),
    ):
        with pytest.raises(ModelCallError) as error:
            _model(create).draft(REQUEST)
        outcomes.append((error.value.reason, error.value.retryable))

    assert outcomes == [
        (FallbackReason.MODEL_TIMEOUT, True),
        (FallbackReason.INVALID_MODEL_OUTPUT, True),
        (FallbackReason.MODEL_REFUSED, False),
        (FallbackReason.INVALID_MODEL_OUTPUT, True),
    ]


def test_an_empty_passage_list_still_gives_a_valid_enum() -> None:
    schema = constrained_schema(("E:C9002:state",), (), ("state",))

    assert schema["$defs"]["DraftStep"]["properties"]["guidance_ids"]["items"]["enum"]


def test_assess_reports_blocked_without_a_model_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)

    assert main(["assess"]) == 1
    assert "Blocked: set OPENAI_API_KEY and OPENAI_MODEL" in capsys.readouterr().err
