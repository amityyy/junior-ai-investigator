"""Shared test helpers. Fixtures here are test data, never a replay of AI output."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from investigator.assessments.reader import (
    AssessmentNotFoundError,
    CaseNotFoundError,
    CitationNotFoundError,
)
from investigator.config import env_value
from investigator.contracts.assessment_detail import (
    AssessmentDetail,
    AssessmentRecord,
    CitationResolution,
)
from investigator.contracts.assessments import AssessmentKind, make_assessment_id
from investigator.contracts.cases import CaseDetail, QueueResponse
from investigator.contracts.common import SourceStatus
from investigator.contracts.runtime import AssessmentBatchRead, LiveAIStatus
from investigator.logging_config import is_event_name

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


class EventLog(logging.Handler):
    """Collects structured events from the ``investigator`` logger for assertions."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        if isinstance(getattr(record, "event", None), str):
            self.records.append(record)

    def events(self, name: str | None = None) -> list[dict[str, Any]]:
        return [
            {"event": r.event, "level": r.levelname, **r.event_fields}  # type: ignore[attr-defined]
            for r in self.records
            if name is None or r.event == name  # type: ignore[attr-defined]
        ]

    def one(self, name: str) -> dict[str, Any]:
        matches = self.events(name)
        assert len(matches) == 1, f"expected one {name} event, got {len(matches)}"
        return matches[0]

    def problems(self) -> list[str]:
        """Badly named events and dropped fields, which mean a call site needs fixing."""
        found = []
        for event in self.events():
            if not is_event_name(event["event"]):
                found.append(f"bad event name {event['event']!r}")
            if "dropped_fields" in event:
                found.append(f"{event['event']} dropped {event['dropped_fields']}")
        return found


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

    # PR #5's full assessment fixture is for C9002; other cases reuse it with their own IDs.
    _TEMPLATE_CASE = "C9002"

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
        self._assessments: dict[str, AssessmentRecord] = {
            case.current_assessment.ref.assessment_id: self._assessment_for(case)
            for case in self._cases.values()
        }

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

    def get_assessment(
        self, case_id: str, assessment_id: str, live_ai: LiveAIStatus
    ) -> AssessmentDetail:
        if case_id not in self._cases:
            raise CaseNotFoundError(case_id)
        record = self._assessments.get(assessment_id)
        if record is None or record.summary.ref.case_id != case_id:
            raise AssessmentNotFoundError(assessment_id)
        return AssessmentDetail(assessment=record, batch=self._queue.batch, live_ai=live_ai)

    def resolve_citation(self, case_id: str, citation_id: str) -> CitationResolution:
        case = self._cases.get(case_id)
        item = next(
            (e for e in (case.evidence if case else []) if e.citation.citation_id == citation_id),
            None,
        )
        if item is None:
            raise CitationNotFoundError(citation_id)
        return CitationResolution(citation=item.citation, evidence=item)

    def _assessment_for(self, case: CaseDetail) -> AssessmentRecord:
        template = load_example("assessment-detail.fixture.json")["assessment"]
        data = json.loads(json.dumps(template).replace(self._TEMPLATE_CASE, case.case_id))
        summary = case.current_assessment
        data.update(
            summary=summary.model_dump(mode="json"),
            lane=case.lane.value,
            holds=[hold.model_dump(mode="json") for hold in case.holds],
            rule_comparison={
                **data["rule_comparison"],
                "baseline_risk": case.rule_baseline_risk.value,
                "assessed_risk": summary.risk_level.value,
                "agrees": case.rule_baseline_risk is summary.risk_level,
            },
        )
        if summary.ref.kind is AssessmentKind.RULES_ONLY_FALLBACK:
            data.update(draft=None, findings=[], model=None)
        return AssessmentRecord.model_validate(data)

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
        self._assessments[new_ref.assessment_id] = self._assessment_for(self._cases[case_id])
        return new_ref.assessment_id
