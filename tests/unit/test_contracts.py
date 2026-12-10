from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from investigator.contracts import (
    AssessmentBatchInfo,
    AssessmentKind,
    AssessmentRef,
    AssessmentSummary,
    BatchProvenance,
    CaseDetail,
    EvidenceItem,
    LiveAIStatus,
    QueueItem,
    QueueResponse,
    ReadResult,
    SourceAvailability,
    SourceKind,
    SourceStatus,
    make_assessment_id,
)
from tests.support import load_example

DIGEST = "ab" * 32
NOW = datetime(2026, 1, 15, tzinfo=UTC)


def _ref(
    case_id: str = "C1050", *, kind: AssessmentKind = AssessmentKind.AI_DRAFT
) -> AssessmentRef:
    return AssessmentRef(
        assessment_id=make_assessment_id(case_id, 1, DIGEST),
        case_id=case_id,
        version=1,
        digest=DIGEST,
        kind=kind,
        created_at=NOW,
    )


class TestReadResult:
    def test_available_requires_data_and_no_reason(self) -> None:
        assert ReadResult[int](status=SourceStatus.AVAILABLE, source_id="s", data=1).data == 1
        with pytest.raises(ValidationError, match="must include data"):
            ReadResult[int](status=SourceStatus.AVAILABLE, source_id="s")
        with pytest.raises(ValidationError, match="must not have a reason_code"):
            ReadResult[int](status=SourceStatus.AVAILABLE, source_id="s", data=1, reason_code="x")

    @pytest.mark.parametrize(
        "status", [SourceStatus.EMPTY, SourceStatus.UNAVAILABLE, SourceStatus.ERROR]
    )
    def test_other_statuses_need_a_reason_and_carry_no_data(self, status: SourceStatus) -> None:
        result = ReadResult[int](status=status, source_id="s", reason_code="not_connected")
        assert result.data is None
        with pytest.raises(ValidationError, match="explain itself"):
            ReadResult[int](status=status, source_id="s")
        with pytest.raises(ValidationError, match="must not include data"):
            ReadResult[int](status=status, source_id="s", data=1, reason_code="x")

    def test_source_availability_follows_the_same_rule(self) -> None:
        with pytest.raises(ValidationError, match="explain itself"):
            SourceAvailability(
                source_id="payments",
                kind=SourceKind.PAYMENTS,
                display_name="Payment records",
                status=SourceStatus.UNAVAILABLE,
            )


class TestAssessmentIdentity:
    def test_id_is_derived_from_case_version_and_digest(self) -> None:
        assert make_assessment_id("C1050", 2, DIGEST) == "asm_C1050_v2_abababababab"

    def test_ref_rejects_an_id_that_does_not_match_its_fields(self) -> None:
        with pytest.raises(ValidationError, match="assessment_id must be"):
            AssessmentRef(
                assessment_id=make_assessment_id("C1050", 1, DIGEST),
                case_id="C1050",
                version=2,
                digest=DIGEST,
                kind=AssessmentKind.AI_DRAFT,
                created_at=NOW,
            )

    def test_timestamps_must_be_timezone_aware(self) -> None:
        naive = {**_ref().model_dump(), "created_at": "2026-01-15T00:00:00"}
        with pytest.raises(ValidationError, match="timezone"):
            AssessmentRef.model_validate(naive)

    @pytest.mark.parametrize(("version", "digest"), [(0, DIGEST), (1, "ABC"), (1, "ab" * 31)])
    def test_bad_inputs_are_rejected(self, version: int, digest: str) -> None:
        with pytest.raises(ValueError, match=r"start at 1|SHA-256"):
            make_assessment_id("C1050", version, digest)


class TestAssessmentSummary:
    def test_ai_draft_needs_a_call_and_confidence(self) -> None:
        with pytest.raises(ValidationError, match="triage_call and confidence"):
            AssessmentSummary(ref=_ref(), risk_level="moderate", takeaway="t")

    def test_fallback_must_explain_why_the_ai_draft_is_missing(self) -> None:
        ref = _ref(kind=AssessmentKind.RULES_ONLY_FALLBACK)
        with pytest.raises(ValidationError, match="must say why"):
            AssessmentSummary(ref=ref, risk_level="low", takeaway="t")
        AssessmentSummary(
            ref=ref, risk_level="low", takeaway="t", fallback_reason="invalid_model_output"
        )

    def test_rejects_case_evidence_from_another_case(self) -> None:
        with pytest.raises(ValidationError, match="different case"):
            AssessmentSummary(
                ref=_ref("C1050"),
                risk_level="moderate",
                triage_call="needs_verification",
                confidence="medium",
                takeaway="t",
                citations=[
                    {"citation_id": "E:C1001:x", "kind": "E", "label": "x", "case_id": "C1001"}
                ],
            )


class TestBatchInfo:
    def _batch(self, **overrides: Any) -> AssessmentBatchInfo:
        values: dict[str, Any] = {
            "batch_id": "b1",
            "provenance": BatchProvenance.REPLAY,
            "generated_at": NOW,
            "case_count": 2,
            "ai_draft_count": 1,
            "rules_only_fallback_count": 1,
            "model": "model-x",
        }
        return AssessmentBatchInfo(**(values | overrides))

    def test_counts_must_add_up(self) -> None:
        with pytest.raises(ValidationError, match="must equal case_count"):
            self._batch(case_count=3)

    def test_replayed_ai_drafts_record_their_model(self) -> None:
        with pytest.raises(ValidationError, match="record the model"):
            self._batch(model=None)

    def test_fixtures_never_claim_to_be_model_output(self) -> None:
        with pytest.raises(ValidationError, match="must not name a model"):
            self._batch(provenance=BatchProvenance.FIXTURE)


class TestLiveAIStatus:
    def test_enabled_requires_a_model(self) -> None:
        with pytest.raises(ValidationError):
            LiveAIStatus(enabled=True)

    def test_disabled_requires_a_reason(self) -> None:
        with pytest.raises(ValidationError):
            LiveAIStatus(enabled=False)


class TestQueueAndCase:
    def test_lane_counts_must_match_items(self) -> None:
        queue = load_example("queue.fixture.json")
        queue["lane_counts"][0]["count"] += 1
        with pytest.raises(ValidationError, match="does not match the items"):
            QueueResponse.model_validate(queue)

    def test_cases_must_be_unique(self) -> None:
        queue = load_example("queue.fixture.json")
        queue["items"].append(queue["items"][0])
        queue["lane_counts"][0]["count"] += 1
        with pytest.raises(ValidationError, match="more than once"):
            QueueResponse.model_validate(queue)

    def test_a_held_case_cannot_sit_in_quick_review(self) -> None:
        item = load_example("queue.fixture.json")["items"][1]
        item["lane"] = "quick_review"
        with pytest.raises(ValidationError, match="cannot be in Quick review"):
            QueueItem.model_validate(item)

    def test_missing_evidence_is_null_never_zero(self) -> None:
        evidence = load_example("case-detail.fixture.json")["evidence"][2]
        assert evidence["value_status"] == "missing"
        evidence["value"] = 0
        with pytest.raises(ValidationError, match="never a placeholder"):
            EvidenceItem.model_validate(evidence)

    def test_case_detail_rejects_evidence_from_another_case(self) -> None:
        detail = load_example("case-detail.fixture.json")
        detail["evidence"][0]["citation"] |= {
            "citation_id": "E:C9003:duplicate_service_billed",
            "case_id": "C9003",
        }
        with pytest.raises(ValidationError, match="belongs to a different case"):
            CaseDetail.model_validate(detail)

    def test_unknown_fields_are_rejected(self) -> None:
        detail = load_example("case-detail.fixture.json")
        detail["fraud_probability"] = 0.9
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            CaseDetail.model_validate(detail)
