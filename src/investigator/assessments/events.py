"""Structured events for assessment runs: what the AI decided, how it compares with the rules,
how long it took and why a draft failed. IDs, labels and counts only, never case text."""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from typing import Any

from investigator.assessments.model import FallbackReason
from investigator.contracts.assessment_detail import AssessmentRecord
from investigator.logging_config import log_event

logger = logging.getLogger("investigator.assessments")


def elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 1)


def assessment_fields(record: AssessmentRecord) -> dict[str, Any]:
    summary = record.summary
    draft = record.draft
    return {
        "case_id": summary.ref.case_id,
        "assessment_id": summary.ref.assessment_id,
        "version": summary.ref.version,
        "kind": summary.ref.kind,
        "risk_level": summary.risk_level,
        "triage_call": summary.triage_call,
        "confidence": summary.confidence,
        "action_type": draft.recommended_action.action_type if draft else None,
        "rule_baseline_risk": record.rule_comparison.baseline_risk,
        "agrees_with_rules": record.rule_comparison.agrees,
        "lane": record.lane,
        "holds": [hold.code for hold in record.holds],
        "findings": len(record.findings),
        "guidance_status": record.guidance.status,
        "guidance_mode": record.guidance.mode,
        "guidance_passages": len(record.guidance.passages),
        "fallback_reason": summary.fallback_reason,
        "model": record.model,
    }


def log_assessment(event: str, record: AssessmentRecord, **extra: Any) -> None:
    log_event(logger, event, **assessment_fields(record), **extra)


def log_attempt_failed(
    event: str,
    case_id: str,
    attempt: int,
    reason: FallbackReason,
    started: float,
    *,
    retryable: bool,
    problems: Sequence[str] = (),
) -> None:
    log_event(
        logger,
        event,
        level=logging.WARNING,
        case_id=case_id,
        attempt=attempt,
        reason=reason,
        retryable=retryable,
        problems=list(problems),
        duration_ms=elapsed_ms(started),
    )
