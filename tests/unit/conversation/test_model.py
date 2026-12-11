from __future__ import annotations

from types import SimpleNamespace

from investigator.conversation.model import OpenAIChatModel
from tests.support import StubResponses
from tests.unit.conversation.conftest import reply


def test_chat_turns_ask_the_model_to_reason() -> None:
    answer = reply()
    responses = StubResponses(answer.model_dump_json())
    model = OpenAIChatModel(
        api_key="unused", model="test-model", client=SimpleNamespace(responses=responses)
    )

    assert model.reply("", [], SimpleNamespace(calls=0)) == answer
    [sent] = responses.requests
    # GPT-5.4 models reason only when asked: their default effort is "none".
    assert sent["reasoning"]["effort"] not in (None, "none")
