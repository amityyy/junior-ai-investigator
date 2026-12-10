"""Case conversation: one thread per case, checked AI replies, and reassessment markers.
Chat reads and explains; it never writes a review decision or changes a case's status."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from investigator.contracts.assessments import AssessmentId, AssessmentSummary
from investigator.contracts.citations import CitationRef
from investigator.contracts.common import CaseId, ContractModel, SourceAvailability
from investigator.contracts.documents import DocumentId
from investigator.contracts.runtime import LiveAIStatus

MAX_QUESTION_CHARS = 2000
MAX_REPLY_CHARS = 1500

MessageId = Annotated[str, StringConstraints(pattern=r"^msg-[1-9][0-9]{0,6}$")]


class MessageRole(StrEnum):
    INVESTIGATOR = "investigator"
    ASSISTANT = "assistant"
    # A version change in the thread, such as "Assessment v1 -> v2".
    MARKER = "marker"


class ReplyKind(StrEnum):
    ANSWER = "answer"
    CLARIFY = "clarify"
    NOT_AVAILABLE = "not_available"
    UPDATED_VIEW = "updated_view"


class ChatMessage(ContractModel):
    message_id: MessageId
    role: MessageRole
    text: Annotated[str, StringConstraints(min_length=1, max_length=MAX_QUESTION_CHARS)]
    # The assessment version the turn was about, or the new version for a marker.
    assessment_id: AssessmentId | None
    reply_kind: ReplyKind | None = None
    citations: list[CitationRef] = Field(default_factory=list, max_length=20)
    document_ids: list[DocumentId] = Field(default_factory=list, max_length=5)
    suggested_step: Annotated[str, StringConstraints(min_length=1, max_length=300)] | None = None
    # What each source said when the AI looked this turn, so "not connected" stays visible.
    sources_checked: list[SourceAvailability] = Field(default_factory=list, max_length=10)
    created_at: AwareDatetime

    @model_validator(mode="after")
    def _role_rules(self) -> Self:
        is_reply = self.role is MessageRole.ASSISTANT
        if is_reply != (self.reply_kind is not None):
            raise ValueError("only an assistant reply has a reply_kind")
        if not is_reply and (self.citations or self.suggested_step or self.sources_checked):
            raise ValueError("only an assistant reply carries citations, steps or source checks")
        if self.role is not MessageRole.INVESTIGATOR and self.document_ids:
            raise ValueError("only an investigator message attaches documents")
        return self


class ChatThread(ContractModel):
    case_id: CaseId
    messages: list[ChatMessage]
    live_ai: LiveAIStatus


class ChatRequest(ContractModel):
    message: Annotated[str, StringConstraints(min_length=1, max_length=MAX_QUESTION_CHARS)]
    # The assessment on screen. Questions about it are answered from that exact version.
    assessment_id: AssessmentId
    document_ids: list[DocumentId] = Field(default_factory=list, max_length=5)


class ChatTurn(ContractModel):
    question: ChatMessage
    reply: ChatMessage


class AssessmentHistory(ContractModel):
    """Every saved version of one case's assessment, oldest first. Versions are never edited."""

    case_id: CaseId
    versions: list[AssessmentSummary] = Field(min_length=1)


class ReassessRequest(ContractModel):
    """The version the investigator is looking at; a newer one makes the request stale."""

    expected_assessment_id: AssessmentId


class ReassessResult(ContractModel):
    previous: AssessmentSummary
    current: AssessmentSummary
    marker: ChatMessage

    @model_validator(mode="after")
    def _new_version(self) -> Self:
        if self.current.ref.case_id != self.previous.ref.case_id:
            raise ValueError("a reassessment stays on the same case")
        if self.current.ref.version <= self.previous.ref.version:
            raise ValueError("a reassessment adds a newer version")
        return self


# Model-facing reply shape; checked by conversation/validation.py before it is saved.
class ReplyDraft(ContractModel):
    kind: ReplyKind
    message: str
    citation_ids: list[str]
    suggested_step: str | None
