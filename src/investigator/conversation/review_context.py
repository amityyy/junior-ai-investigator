"""Read the investigator's saved review for chat and reassessment. Attributed to the investigator,
so the model treats it as their judgment rather than as case evidence."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from investigator.assessments.reader import AssessmentsNotReadyError, CaseNotFoundError
from investigator.contracts.review import CaseReview
from investigator.conversation.tools import ReviewContext

ATTRIBUTION = "Recorded by the investigator, not the AI: their judgment, not case evidence."
MAX_NOTES = 10


def review_context_from(review: Callable[[str], CaseReview]) -> ReviewContext:
    def read(case_id: str) -> dict[str, Any]:
        try:
            saved = review(case_id)
        except (AssessmentsNotReadyError, CaseNotFoundError):
            return {"status": "unavailable", "reason": "no review can be read for this case"}
        latest = saved.dispositions[-1] if saved.dispositions else None
        return {
            "status": "available",
            "attribution": ATTRIBUTION,
            "review_status": saved.review_status.value,
            "finding_decisions": [
                {
                    "finding": d.finding_text,
                    "verdict": d.verdict.value,
                    "reason": d.reason,
                    "about_assessment": d.assessment_id,
                }
                for d in saved.finding_decisions
            ],
            "notes": [{"text": n.text, "about": n.citation_id} for n in saved.notes[-MAX_NOTES:]],
            "latest_decision": (
                {"status": latest.status.value, "reason": latest.reason} if latest else None
            ),
        }

    return read


def review_brief(context: dict[str, Any]) -> str:
    """Reassessment text: the investigator's verdicts and notes, or "" when there are none."""
    if context.get("status") != "available":
        return ""
    lines = [
        f"- {d['verdict']}: {d['finding']}" + (f" (reason: {d['reason']})" if d["reason"] else "")
        for d in context["finding_decisions"]
    ]
    lines += [f"- note: {n['text']}" for n in context["notes"]]
    if not lines:
        return ""
    return (
        "\nInvestigator review of earlier versions. This is their judgment, not case evidence:"
        " weigh it, do not cite it, and do not copy numbers from it.\n" + "\n".join(lines) + "\n"
    )
