from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from investigator.assessments.evidence_pack import build_pack
from investigator.assessments.model import ModelCallError
from investigator.conversation import OpenAIChatModel
from investigator.conversation.tools import MAX_TOOL_ROUNDS, ToolBox
from investigator.referrals import load_referral_csv
from investigator.rules import evaluate_case
from tests.support import EDGE_CASES_CSV
from tests.unit.conversation.conftest import reply


class _Item(SimpleNamespace):
    def model_dump(self, **_: Any) -> dict[str, Any]:
        return dict(vars(self))


def _call(name: str = "get_case_evidence") -> SimpleNamespace:
    item = _Item(type="function_call", name=name, arguments='{"fields": null}', call_id="call-1")
    return SimpleNamespace(output=[_Item(type="reasoning", encrypted_content="x"), item])


def _answer() -> SimpleNamespace:
    return SimpleNamespace(output=[], status="completed", output_text=reply().model_dump_json())


class _Client:
    def __init__(self, *responses: SimpleNamespace) -> None:
        self.requests: list[dict[str, Any]] = []
        self._responses = list(responses)
        self.responses = self

    def create(self, **request: Any) -> SimpleNamespace:
        self.requests.append({**request, "input": list(request["input"])})
        return self._responses.pop(0) if len(self._responses) > 1 else self._responses[0]


def _tools() -> ToolBox:
    pack = build_pack(evaluate_case(load_referral_csv(EDGE_CASES_CSV), "C9002"), ())
    return ToolBox(pack=pack, sources=[], documents=None, knowledge=None)


def test_tool_results_and_reasoning_are_sent_back_before_the_answer() -> None:
    client = _Client(_call(), _answer())
    tools = _tools()

    draft = OpenAIChatModel(api_key="k", model="m", client=client).reply("i", [], tools)

    assert draft.message
    second = client.requests[1]["input"]
    assert [item["type"] for item in second] == [
        "reasoning",
        "function_call",
        "function_call_output",
    ]
    assert "E:C9002:" in json.loads(second[-1]["output"])["evidence"][0]["id"]
    assert client.requests[0]["store"] is False


def test_the_tool_loop_is_bounded() -> None:
    client = _Client(_call())
    model = OpenAIChatModel(api_key="k", model="m", client=client)

    with pytest.raises(ModelCallError):
        model.reply("i", [], _tools())

    assert len(client.requests) == MAX_TOOL_ROUNDS + 1
    assert client.requests[-1]["tool_choice"] == "none"
