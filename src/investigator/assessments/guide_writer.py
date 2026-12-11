"""Write the batch's signal guide: ask the model, check the guide, retry once with the failed
checks. A batch never runs on an unchecked guide; if both attempts fail, the run stops."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from investigator.assessments.events import elapsed_ms
from investigator.assessments.model import FallbackReason, ModelCallError
from investigator.assessments.signal_guide import (
    GUIDE_PROMPT_VERSION,
    SignalGuideModel,
    build_guide_request,
    check_guide,
    make_guide_id,
    with_guide_feedback,
)
from investigator.contracts.signal_guide import SignalFacts, SignalGuide, SignalGuideNote
from investigator.logging_config import log_event

MAX_ATTEMPTS = 2

logger = logging.getLogger("investigator.assessments")


class GuideFailedError(RuntimeError):
    def __init__(self, reason: FallbackReason, problems: Sequence[str] = ()) -> None:
        super().__init__(reason.value)
        self.reason = reason
        self.problems = list(problems)


def write_signal_guide(
    model: SignalGuideModel,
    facts: SignalFacts,
    notes: Sequence[SignalGuideNote] = (),
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC).replace(microsecond=0),
) -> SignalGuide:
    started = time.perf_counter()
    request = build_guide_request(facts, notes)
    reason = FallbackReason.INVALID_MODEL_OUTPUT
    problems: list[str] = []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            draft = model.guide(request)
        except ModelCallError as exc:
            reason = exc.reason
            _failed(attempt, reason, started, retryable=exc.retryable)
            if not exc.retryable:
                break
            continue
        problems = check_guide(draft, facts)
        if problems:
            reason = FallbackReason.INVALID_MODEL_OUTPUT
            _failed(attempt, reason, started, retryable=True, problems=problems)
            request = with_guide_feedback(request, problems)
            continue
        guide = SignalGuide(
            guide_id=make_guide_id(draft, facts, model.name),
            draft=draft,
            facts=facts,
            model=model.name,
            prompt_version=GUIDE_PROMPT_VERSION,
            generated_at=clock(),
            notes_considered=len(notes),
        )
        log_event(
            logger,
            "assessment.guide_completed",
            guide_id=guide.guide_id,
            attempts=attempt,
            note_count=len(notes),
            primary_signals=[s.signal for s in draft.signals if s.role.value == "primary"],
            model=model.name,
            duration_ms=elapsed_ms(started),
        )
        return guide
    raise GuideFailedError(reason, problems)


def _failed(
    attempt: int,
    reason: FallbackReason,
    started: float,
    *,
    retryable: bool,
    problems: Sequence[str] = (),
) -> None:
    log_event(
        logger,
        "assessment.guide_attempt_failed",
        level=logging.WARNING,
        attempt=attempt,
        reason=reason,
        retryable=retryable,
        problems=list(problems[:3]),
        duration_ms=elapsed_ms(started),
    )
