"""Turn a validated draft, or a fallback, into a saved assessment record. The app attaches
source labels, required first steps, the rule comparison, holds and the lane; the model cannot."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from investigator.assessments.evidence_pack import CasePack
from investigator.assessments.model import FallbackReason
from investigator.contracts.assessment_detail import (
    AssessmentDraft,
    AssessmentRecord,
    AssessmentVersions,
    GuidanceRetrieval,
    LabeledFinding,
    LabeledStep,
    RuleComparison,
    SignalWeight,
    SourceLabel,
)
from investigator.contracts.assessments import (
    AssessmentKind,
    AssessmentRef,
    AssessmentSummary,
    RiskLevel,
    make_assessment_id,
)
from investigator.contracts.cases import CaseHold, HoldCode
from investigator.contracts.citations import CitationKind, CitationRef, parse_citation_id
from investigator.referrals.evidence import evidence_label
from investigator.referrals.schema import ReferralField
from investigator.rules.report import CaseBaseline
from investigator.rules.safety import lane_for

DRAFT_SCHEMA_VERSION = hashlib.sha256(
    json.dumps(AssessmentDraft.model_json_schema(), sort_keys=True).encode("utf-8")
).hexdigest()[:12]

_MAX_LABEL = 200
_MAX_TEXT = 300
_MAX_TAKEAWAY = 400
_MAX_CITATIONS = 20
_MAX_STEP_CITATIONS = 8


def disagreement_hold(case: CaseBaseline, assessed: RiskLevel) -> CaseHold | None:
    """Design plan section 2, limit 3: a Low call where the rules rated the case higher keeps it
    out of Quick review, so the disagreement is decided on the full case page. It never blocks a
    closure there. Rating a case higher than the rules is always allowed."""
    baseline = case.risk
    if assessed is not RiskLevel.LOW or baseline is RiskLevel.LOW:
        return None
    if baseline is RiskLevel.MODERATE and case.baseline.integrity_flags:
        reason = "the rules rated it Moderate because of a billing integrity flag"
    else:
        reason = f"the rules rated it {baseline.value.capitalize()}"
    return CaseHold(
        code=HoldCode.AI_RULES_DISAGREEMENT,
        message=f"The AI rated this case Low, but {reason}. Review the disagreement first.",
    )


def build_ai_record(
    pack: CasePack,
    guidance: GuidanceRetrieval,
    draft: AssessmentDraft,
    *,
    model: str,
    versions: AssessmentVersions,
    generated_at: datetime,
    version: int = 1,
) -> AssessmentRecord:
    refs = _Refs(pack, guidance)
    disagreement = disagreement_hold(pack.case, draft.risk_level)
    holds = [*pack.case.holds, *([disagreement] if disagreement else [])]
    steps = [
        *_hold_steps(pack, refs),
        *(
            LabeledStep(
                text=step.text,
                evidence=refs.many([*step.evidence_ids, *step.guidance_ids], _MAX_STEP_CITATIONS),
                # Only a validated K citation makes a step source-backed; otherwise it is ours.
                label=SourceLabel.SOURCE_BACKED
                if step.guidance_ids
                else SourceLabel.PROTOTYPE_ASSUMPTION,
                playbook_check_id=step.playbook_check_id,
            )
            for step in draft.recommended_action.steps
        ),
    ]
    findings = [
        LabeledFinding(
            finding_id=f"f{index}",
            text=finding.text,
            evidence=refs.many(finding.evidence_ids, _MAX_STEP_CITATIONS),
            label=SourceLabel.FROM_THE_DATA,
        )
        for index, finding in enumerate(draft.findings, start=1)
    ]
    cited = [
        *draft.case_for.evidence_ids,
        *draft.case_against.evidence_ids,
        *(
            citation_id
            for weighting in draft.signal_weighting
            if weighting.weight is not SignalWeight.DISCOUNTED
            for citation_id in weighting.evidence_ids
        ),
        *(
            item
            for link in draft.verification_guidance
            for item in (link.observation_id, link.passage_id)
        ),
    ]
    content = draft.model_dump(mode="json")
    return _record(
        pack,
        guidance,
        kind=AssessmentKind.AI_DRAFT,
        risk=draft.risk_level,
        holds=holds,
        steps=steps,
        findings=findings,
        summary_fields={
            "triage_call": draft.triage_call,
            "confidence": draft.confidence,
            "takeaway": draft.takeaway,
            "citations": refs.many(cited, _MAX_CITATIONS),
            "fallback_reason": None,
        },
        draft=draft,
        content=content,
        model=model,
        versions=versions,
        generated_at=generated_at,
        version=version,
    )


def build_fallback_record(
    pack: CasePack,
    guidance: GuidanceRetrieval,
    reason: FallbackReason,
    *,
    versions: AssessmentVersions,
    generated_at: datetime,
) -> AssessmentRecord:
    """The labeled rules-only fallback. It is never counted or shown as an AI assessment."""
    refs = _Refs(pack, guidance)
    baseline = pack.case.baseline
    steps = [
        *_hold_steps(pack, refs),
        *(
            LabeledStep(
                text=_clip(f"{matched.check.title}: {matched.check.record_to_check}.", _MAX_TEXT),
                evidence=refs.many(matched.citation_ids, _MAX_STEP_CITATIONS),
                label=SourceLabel.PROTOTYPE_ASSUMPTION,
                playbook_check_id=matched.check.check_id,
            )
            for matched in pack.checks
        ),
    ][:6]
    if not steps:
        steps = [
            LabeledStep(
                text="Confirm the supplied signals and record why no further SIU work is needed.",
                label=SourceLabel.PROTOTYPE_ASSUMPTION,
            )
        ]
    takeaway = _clip(
        f"Rules-only fallback (AI draft unavailable). {baseline.reasons[0]}", _MAX_TAKEAWAY
    )
    return _record(
        pack,
        guidance,
        kind=AssessmentKind.RULES_ONLY_FALLBACK,
        risk=pack.case.risk,
        holds=list(pack.case.holds),
        steps=steps,
        findings=[],
        summary_fields={
            "triage_call": None,
            "confidence": None,
            "takeaway": takeaway,
            "citations": refs.many(baseline.citation_ids, _MAX_CITATIONS),
            "fallback_reason": reason.value,
        },
        draft=None,
        content={"fallback_reason": reason.value, "takeaway": takeaway},
        model=None,
        versions=versions,
        generated_at=generated_at,
        version=1,
    )


def digest_for(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()


def _record(
    pack: CasePack,
    guidance: GuidanceRetrieval,
    *,
    kind: AssessmentKind,
    risk: RiskLevel,
    holds: list[CaseHold],
    steps: list[LabeledStep],
    findings: list[LabeledFinding],
    summary_fields: dict[str, Any],
    draft: AssessmentDraft | None,
    content: dict[str, Any],
    model: str | None,
    versions: AssessmentVersions,
    generated_at: datetime,
    version: int,
) -> AssessmentRecord:
    case = pack.case
    # The digest covers what the assessment was based on and what it says, not when it ran.
    basis: dict[str, Any] = {
        "case_id": case.case_id,
        "version": version,
        "kind": kind.value,
        "evidence": [item.model_dump(mode="json") for item in pack.evidence],
        "sources": [source.model_dump(mode="json") for source in pack.sources],
        "guidance": [p.citation_id for p in guidance.passages],
        "guidance_status": guidance.status.value,
        "versions": versions.model_dump(mode="json"),
        "model": model,
        "content": content,
    }
    # Added only when present, so batch digests stay comparable with earlier runs.
    if pack.documents:
        basis["documents"] = [page.model_dump(mode="json") for page in pack.documents]
    digest = digest_for(basis)
    ref = AssessmentRef(
        assessment_id=make_assessment_id(case.case_id, version, digest),
        case_id=case.case_id,
        version=version,
        digest=digest,
        kind=kind,
        created_at=generated_at,
    )
    summary = AssessmentSummary(
        ref=ref, risk_level=risk, first_step=steps[0].text, **summary_fields
    )
    return AssessmentRecord(
        summary=summary,
        lane=lane_for(risk, holds),
        holds=holds,
        rule_comparison=RuleComparison(
            baseline_risk=case.risk,
            assessed_risk=risk,
            agrees=case.risk is risk,
            baseline_reasons=[_clip(reason, _MAX_TEXT) for reason in case.baseline.reasons[:6]],
        ),
        draft=draft,
        findings=findings,
        steps=steps,
        evidence=list(pack.evidence),
        document_pages=list(pack.documents),
        guidance=guidance,
        versions=versions,
        model=model,
        generated_at=generated_at,
    )


def _hold_steps(pack: CasePack, refs: _Refs) -> list[LabeledStep]:
    """Design plan safety limits: a shared claim number or an unknown input is checked first."""
    referral = pack.case.referral
    steps = []
    for hold in pack.case.holds:
        if hold.code is HoldCode.SHARED_CLAIM_NUMBER:
            cited = [referral.citation_id(ReferralField.CLAIM_NUMBER)]
        elif hold.code is HoldCode.MISSING_REQUIRED_INPUT:
            cited = [referral.citation_id(name) for name in pack.case.baseline.unknown_inputs]
        else:
            continue
        steps.append(
            LabeledStep(
                text=_clip(hold.message, _MAX_TEXT),
                evidence=refs.many(cited, _MAX_STEP_CITATIONS),
                label=SourceLabel.FROM_THE_DATA,
                required_by_hold=True,
            )
        )
    return steps


class _Refs:
    """Builds CitationRefs with readable labels for IDs that validation already accepted."""

    def __init__(self, pack: CasePack, guidance: GuidanceRetrieval) -> None:
        self._pack = pack
        self._passages = {passage.citation_id: passage for passage in guidance.passages}

    def many(self, citation_ids: Iterable[str], limit: int) -> list[CitationRef]:
        unique = list(dict.fromkeys(citation_ids))[:limit]
        return [self.one(citation_id) for citation_id in unique]

    def one(self, citation_id: str) -> CitationRef:
        parsed = parse_citation_id(citation_id)
        page = self._pack.document_page(citation_id)
        if parsed.kind is CitationKind.PUBLIC_GUIDANCE:
            passage = self._passages[citation_id]
            label = f"{passage.source.publisher}: {passage.heading or passage.locator}"
        elif page is not None:
            label = f"{page.citation.label} (investigator-supplied)"
        else:
            item = self._pack.evidence_item(citation_id)
            label = evidence_label(item) if item else citation_id
        return CitationRef(
            citation_id=citation_id,
            kind=parsed.kind,
            label=_clip(label, _MAX_LABEL),
            case_id=parsed.case_id,
        )


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[: limit - 1]}…"
