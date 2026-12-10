"""Shared test helpers. Fixtures here are test data, never a replay of AI output."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from investigator.assessments.reader import CaseNotFoundError
from investigator.config import env_value
from investigator.contracts.assessments import make_assessment_id
from investigator.contracts.cases import CaseDetail, QueueResponse
from investigator.contracts.common import SourceStatus
from investigator.contracts.runtime import AssessmentBatchRead, LiveAIStatus

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_DIR = REPO_ROOT / "contracts" / "examples"
DEFAULT_SUPPLIED_REFERRALS_CSV = REPO_ROOT / "data" / "sample_cases.csv"
EDGE_CASES_CSV = REPO_ROOT / "tests" / "fixtures" / "referrals" / "edge_cases.csv"
FIXED_UPLOADED_AT = datetime(2026, 1, 15, 9, 30, tzinfo=UTC)


def postgres_test_url(environ: Mapping[str, str] | None = None) -> str | None:
    """A disposable PostgreSQL database for integration tests, or None if not configured."""
    return env_value("INVESTIGATOR_TEST_DATABASE_URL", environ)


def supplied_referrals_csv(environ: Mapping[str, str] | None = None) -> Path | None:
    """The supplied 50-case CSV if present locally. It is not committed to the repository."""
    configured = env_value("INVESTIGATOR_REFERRALS_CSV", environ)
    path = Path(configured) if configured else DEFAULT_SUPPLIED_REFERRALS_CSV
    return path if path.is_file() else None


def live_tests_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Real model calls run only when explicitly requested and fully configured."""
    return (
        env_value("INVESTIGATOR_RUN_LIVE_TESTS", environ) == "1"
        and env_value("OPENAI_API_KEY", environ) is not None
        and env_value("OPENAI_MODEL", environ) is not None
    )


def load_example(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((EXAMPLES_DIR / name).read_text(encoding="utf-8"))
    return data


class FixtureAssessmentReader:
    """Serves the hand-written fixture examples through the real reader protocol."""

    def __init__(self) -> None:
        self._queue = QueueResponse.model_validate(load_example("queue.fixture.json"))
        self._case = CaseDetail.model_validate(load_example("case-detail.fixture.json"))

    def batch_status(self) -> AssessmentBatchRead:
        return AssessmentBatchRead(
            status=SourceStatus.AVAILABLE, source_id="assessment_batch", data=self._queue.batch
        )

    def get_queue(self, live_ai: LiveAIStatus) -> QueueResponse:
        return self._queue.model_copy(update={"live_ai": live_ai})

    def get_case(self, case_id: str, live_ai: LiveAIStatus) -> CaseDetail:
        if case_id != self._case.case_id:
            raise CaseNotFoundError(case_id)
        return self._case.model_copy(update={"live_ai": live_ai})


class WorkspaceFixtureReader:
    """Serves every case in the queue fixture, built from the contract examples. ``reassess``
    stands in for a newer assessment version so stale writes can be tested."""

    def __init__(self) -> None:
        self._queue = QueueResponse.model_validate(load_example("queue.fixture.json"))
        detail = CaseDetail.model_validate(load_example("case-detail.fixture.json"))
        self._cases: dict[str, CaseDetail] = {}
        for item in self._queue.items:
            if item.case_id == detail.case_id:
                self._cases[item.case_id] = detail
                continue
            # Other queue rows reuse the one detail fixture, with their own queue values.
            self._cases[item.case_id] = detail.model_copy(
                update={
                    "case_id": item.case_id,
                    "claim_number": f"LTC-{item.case_id[1:]}000",
                    "care_type": item.care_type,
                    "lane": item.lane,
                    "review_status": item.review_status,
                    "rule_baseline_risk": item.rule_baseline_risk,
                    "current_assessment": item.assessment,
                    "holds": item.holds,
                    "evidence": [],
                }
            )

    def batch_status(self) -> AssessmentBatchRead:
        return AssessmentBatchRead(
            status=SourceStatus.AVAILABLE, source_id="assessment_batch", data=self._queue.batch
        )

    def get_queue(self, live_ai: LiveAIStatus) -> QueueResponse:
        return self._queue.model_copy(update={"live_ai": live_ai})

    def get_case(self, case_id: str, live_ai: LiveAIStatus) -> CaseDetail:
        if case_id not in self._cases:
            raise CaseNotFoundError(case_id)
        return self._cases[case_id].model_copy(update={"live_ai": live_ai})

    def reassess(self, case_id: str) -> str:
        """Replace the case's assessment with the next version and return its ID."""
        case = self._cases[case_id]
        ref = case.current_assessment.ref
        digest = "f" * 64
        new_ref = ref.model_copy(
            update={
                "version": ref.version + 1,
                "digest": digest,
                "assessment_id": make_assessment_id(case_id, ref.version + 1, digest),
            }
        )
        summary = case.current_assessment.model_copy(update={"ref": new_ref})
        self._cases[case_id] = case.model_copy(update={"current_assessment": summary})
        return new_ref.assessment_id
