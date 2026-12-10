"""Shows the investigator's saved status and lane moves on the queue and case reads; the status
is human-owned, so only saved decisions set it. Wraps any ``AssessmentReader``."""

from __future__ import annotations

from collections import Counter

from investigator.assessments.reader import AssessmentReader
from investigator.contracts.cases import (
    CaseDetail,
    Lane,
    LaneCount,
    QueueItem,
    QueueResponse,
    ReviewStatus,
)
from investigator.contracts.runtime import AssessmentBatchRead, LiveAIStatus
from investigator.review.repository import SqliteReviewRepository


class ReviewStatusOverlay:
    def __init__(self, inner: AssessmentReader, repository: SqliteReviewRepository) -> None:
        self._inner = inner
        self._repository = repository

    @property
    def inner(self) -> AssessmentReader:
        """The batch as prepared, without human decisions. The review service reads this."""
        return self._inner

    def batch_status(self) -> AssessmentBatchRead:
        return self._inner.batch_status()

    def get_queue(self, live_ai: LiveAIStatus) -> QueueResponse:
        queue = self._inner.get_queue(live_ai)
        statuses = self._repository.latest_statuses()
        lanes = self._repository.lane_overrides()
        items = [_apply(item, statuses, lanes) for item in queue.items]
        # A lane move changes which lane a case is in, so recount from the updated items.
        counts = Counter(item.lane for item in items)
        return QueueResponse(
            batch=queue.batch,
            live_ai=queue.live_ai,
            lane_counts=[LaneCount(lane=lane, count=counts[lane]) for lane in Lane],
            items=items,
        )

    def get_case(self, case_id: str, live_ai: LiveAIStatus) -> CaseDetail:
        case = self._inner.get_case(case_id, live_ai)
        statuses = self._repository.latest_statuses()
        lanes = self._repository.lane_overrides()
        return case.model_copy(
            update={
                "review_status": statuses.get(case_id, ReviewStatus.NOT_STARTED),
                "lane": lanes.get(case_id, case.lane),
            }
        )


def _apply(item: QueueItem, statuses: dict[str, ReviewStatus], lanes: dict[str, Lane]) -> QueueItem:
    # No saved decision means not started, whatever status the batch file carries.
    return item.model_copy(
        update={
            "review_status": statuses.get(item.case_id, ReviewStatus.NOT_STARTED),
            "lane": lanes.get(item.case_id, item.lane),
        }
    )
