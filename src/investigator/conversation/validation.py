"""Code checks on a chat reply before it is saved or shown. Like assessment checks, they catch
wrong citations and unsafe wording; they cannot judge whether the reasoning is sound."""

from __future__ import annotations

from investigator.assessments.validation import states_conclusion
from investigator.contracts.citations import CitationKind, InvalidCitationIdError, parse_citation_id
from investigator.contracts.conversation import ReplyDraft, ReplyKind

MAX_MESSAGE = 1500
MAX_STEP = 300
MAX_CITATIONS = 20


class ReplyRejectedError(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def check_reply(draft: ReplyDraft, *, case_id: str, allowed_ids: set[str]) -> None:
    """``allowed_ids``: citations in the saved assessment plus whatever tools read this turn."""
    problems: list[str] = []
    if not draft.message.strip() or len(draft.message) > MAX_MESSAGE:
        problems.append(f"message must be 1 to {MAX_MESSAGE} characters")
    if draft.suggested_step is not None and not 0 < len(draft.suggested_step.strip()) <= MAX_STEP:
        problems.append(f"suggested_step must be 1 to {MAX_STEP} characters or null")
    if len(draft.citation_ids) > MAX_CITATIONS:
        problems.append(f"at most {MAX_CITATIONS} citations")
    case_facts = 0
    for citation_id in draft.citation_ids:
        try:
            parsed = parse_citation_id(citation_id)
        except InvalidCitationIdError:
            problems.append(f"malformed citation {citation_id!r}")
            continue
        if parsed.kind not in (
            CitationKind.CASE_EVIDENCE,
            CitationKind.DOCUMENT,
            CitationKind.PUBLIC_GUIDANCE,
        ):
            problems.append(f"{citation_id!r} is not a citation chat may use")
        elif parsed.kind.is_case_bound and parsed.case_id != case_id:
            problems.append(f"{citation_id!r} belongs to another case")
        elif citation_id not in allowed_ids:
            problems.append(f"{citation_id!r} was not in the saved assessment or read this turn")
        else:
            case_facts += parsed.kind.is_case_evidence
    # A changed view must rest on case evidence; public guidance alone cannot change the facts.
    if draft.kind is ReplyKind.UPDATED_VIEW and case_facts == 0:
        problems.append("an updated view must cite the case evidence or page that changed it")
    for text in (draft.message, draft.suggested_step or ""):
        if states_conclusion(text):
            problems.append("the reply states a conclusion the AI may not draw")
    if problems:
        raise ReplyRejectedError(problems)
