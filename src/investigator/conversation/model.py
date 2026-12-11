"""The chat model behind a protocol. The OpenAI adapter runs a bounded loop of read-only tool
calls, then returns a structured ReplyDraft; failures become ModelCallError with a reason."""

from __future__ import annotations

import logging
from typing import Any, Final, Protocol

import openai
from openai.lib._pydantic import to_strict_json_schema
from pydantic import ValidationError

from investigator.assessments.model import DEFAULT_TIMEOUT_SECONDS, FallbackReason, ModelCallError
from investigator.contracts.conversation import ReplyDraft
from investigator.conversation.tools import (
    MAX_TOOL_CALLS,
    MAX_TOOL_ROUNDS,
    TOOL_DEFINITIONS,
    ToolBox,
)

logger = logging.getLogger("investigator.conversation")

# Some reasoning, kept low so a chat turn stays quick. Bump CHAT_PROMPT_VERSION when it changes.
CHAT_REASONING_EFFORT: Final = "low"

_REPLY_FORMAT = {
    "format": {
        "type": "json_schema",
        "name": "case_reply",
        "schema": to_strict_json_schema(ReplyDraft),
        "strict": True,
    }
}


class ChatModel(Protocol):
    @property
    def name(self) -> str: ...

    def reply(
        self, instructions: str, input_items: list[dict[str, Any]], tools: ToolBox
    ) -> ReplyDraft:
        """Answer one turn, calling tools through ``tools``, or raise ModelCallError."""
        ...


class OpenAIChatModel:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        client: openai.OpenAI | None = None,
    ) -> None:
        self._model = model
        self._client = client or openai.OpenAI(
            api_key=api_key, timeout=timeout_seconds, max_retries=0
        )

    @property
    def name(self) -> str:
        return self._model

    def reply(
        self, instructions: str, input_items: list[dict[str, Any]], tools: ToolBox
    ) -> ReplyDraft:
        items = list(input_items)
        for round_number in range(MAX_TOOL_ROUNDS + 1):
            # After the last round or the call budget, the model must answer without tools.
            exhausted = round_number == MAX_TOOL_ROUNDS or tools.calls >= MAX_TOOL_CALLS
            response = self._call(instructions, items, "none" if exhausted else "auto")
            calls = [item for item in response.output if item.type == "function_call"]
            if not calls:
                return _parse(response)
            # Carry reasoning and calls forward; with store=False nothing is kept server-side.
            items += [item.model_dump(mode="json", exclude_none=True) for item in response.output]
            for call in calls:
                within_budget = tools.calls < MAX_TOOL_CALLS
                output = (
                    tools.run(call.name, call.arguments)
                    if within_budget
                    else '{"error": "tool call limit reached; answer with what you have"}'
                )
                items.append(
                    {"type": "function_call_output", "call_id": call.call_id, "output": output}
                )
        raise ModelCallError(FallbackReason.INVALID_MODEL_OUTPUT, retryable=False)

    def _call(self, instructions: str, items: list[dict[str, Any]], tool_choice: str) -> Any:
        # Built as a dict: the SDK's overloads cannot type tool and format dicts precisely.
        request: dict[str, Any] = {
            "model": self._model,
            "instructions": instructions,
            "input": items,
            "tools": TOOL_DEFINITIONS,
            "tool_choice": tool_choice,
            "text": _REPLY_FORMAT,
            "reasoning": {"effort": CHAT_REASONING_EFFORT},
            "include": ["reasoning.encrypted_content"],
            "store": False,
        }
        try:
            return self._client.responses.create(**request)
        except openai.APITimeoutError:
            raise ModelCallError(FallbackReason.MODEL_TIMEOUT, retryable=True) from None
        except (openai.RateLimitError, openai.APIConnectionError, openai.InternalServerError):
            raise ModelCallError(FallbackReason.MODEL_ERROR, retryable=True) from None
        except openai.OpenAIError as exc:
            # Log the type only; the message can echo the request, which holds case evidence.
            logger.warning("chat model call failed: %s", type(exc).__name__)
            raise ModelCallError(FallbackReason.MODEL_ERROR, retryable=False) from None


def _parse(response: Any) -> ReplyDraft:
    if response.status == "incomplete" or not response.output_text:
        raise ModelCallError(FallbackReason.INVALID_MODEL_OUTPUT, retryable=True)
    try:
        return ReplyDraft.model_validate_json(response.output_text)
    except ValidationError:
        raise ModelCallError(FallbackReason.INVALID_MODEL_OUTPUT, retryable=True) from None
