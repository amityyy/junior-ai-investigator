"""Read the loaded batch's signal guide and save investigators' notes on it. A note is the
investigator's view, never evidence; the next guide reads every note before it is written."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from investigator.assessments.signal_context import SIGNAL_NAMES
from investigator.assessments.store import AssessmentStore
from investigator.contracts.signal_guide import (
    SignalGuideNote,
    SignalGuideNoteRequest,
    SignalGuideRead,
)

LOCAL_INVESTIGATOR = "Local investigator"


class GuideNotFoundError(LookupError):
    """No batch with a signal guide is loaded."""


class StaleGuideError(RuntimeError):
    def __init__(self, expected: str, current: str) -> None:
        super().__init__(current)
        self.expected = expected
        self.current = current


class UnknownSignalError(ValueError):
    pass


class SignalGuideService:
    def __init__(
        self,
        store: AssessmentStore,
        *,
        author: str = LOCAL_INVESTIGATOR,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC).replace(microsecond=0),
    ) -> None:
        self._store = store
        self._author = author
        self._clock = clock

    def read(self) -> SignalGuideRead:
        stored = self._store.current_batch()
        guide = self._store.signal_guide(stored.info.batch_id) if stored else None
        return SignalGuideRead(guide=guide, notes=self._store.guide_notes())

    def add_note(self, request: SignalGuideNoteRequest) -> SignalGuideNote:
        current = self.read().guide
        if current is None:
            raise GuideNotFoundError
        # A note answers the guide on screen; a newer guide may already say something else.
        if request.guide_id != current.guide_id:
            raise StaleGuideError(request.guide_id, current.guide_id)
        if request.signal is not None and request.signal not in SIGNAL_NAMES:
            raise UnknownSignalError(request.signal)
        return self._store.add_guide_note(
            guide_id=current.guide_id,
            signal=request.signal,
            text=request.text.strip(),
            author=self._author,
            created_at=self._clock(),
        )
