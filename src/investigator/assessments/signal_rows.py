"""The ten screening signals as the workspace shows them: each value, where it sits among
referred cases of the same care setting, and how the current AI assessment used it."""

from __future__ import annotations

from investigator.assessments.signal_context import SIGNALS, BatchSignals
from investigator.contracts.assessment_detail import AssessmentRecord
from investigator.contracts.cases import CaseSignal, EvidenceValueStatus, SignalUse
from investigator.referrals.evidence import evidence_items
from investigator.referrals.models import Referral


def case_signals(
    referral: Referral, record: AssessmentRecord | None, signals: BatchSignals
) -> list[CaseSignal]:
    items = {item.citation.citation_id: item for item in evidence_items(referral)}
    weights = (
        {w.signal: SignalUse(w.weight.value) for w in record.draft.signal_weighting}
        if record is not None and record.draft is not None
        else {}
    )
    rows = []
    for name in SIGNALS:
        item = items[referral.citation_id(name)]
        present = item.value_status is EvidenceValueStatus.PRESENT
        rows.append(
            CaseSignal(
                field=name.value,
                label=item.label,
                value=item.value,
                value_status=item.value_status,
                context=signals.context(referral, name) if present else None,
                ai_use=weights.get(name.value, SignalUse.NOT_WEIGHED),
                citation_id=item.citation.citation_id,
            )
        )
    return rows
