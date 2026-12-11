"""The ten screening signals with the checklist's reading of each, for the queue and the case
page. Display only: neither the checklist band nor the AI's call is computed from this list."""

from __future__ import annotations

from investigator.contracts.cases import CaseSignal, ChecklistLevel, EvidenceValueStatus
from investigator.referrals.evidence import evidence_items
from investigator.referrals.models import Referral
from investigator.referrals.schema import ReferralField
from investigator.rules.baseline import RuleBaseline, SignalLevel, evaluate_baseline
from investigator.rules.cutoffs import BILLING_INTEGRITY_FLAGS, SHARED_CONTACT_FLAG

_F = ReferralField
# Billing integrity first, then the scored numbers, then relationship and context signals.
SIGNAL_FIELDS = (
    _F.DUPLICATE_SERVICE_BILLED,
    _F.SERVICE_OVERLAP_OTHER_PROVIDER,
    _F.WEEKLY_VISIT_FREQUENCY,
    _F.MEMBER_PROVIDER_DISTANCE_MILES,
    _F.WEEKEND_BILLING_RATIO,
    _F.AMOUNT_VS_PEER_AVG_PCT,
    _F.ROUND_DOLLAR_BILLING_RATIO,
    _F.SHARED_CONTACT_WITH_PROVIDER,
    _F.RECENT_POLICY_CHANGE_FLAG,
    _F.PRIOR_CLAIMS_LAST_12MO,
)
# Each of these flags, when set, makes the checklist at least Moderate on its own.
_CHECKLIST_FLAGS = frozenset((*BILLING_INTEGRITY_FLAGS, SHARED_CONTACT_FLAG))
_LEVELS = {
    SignalLevel.ELEVATED: ChecklistLevel.ELEVATED,
    SignalLevel.WATCH: ChecklistLevel.WATCH,
    SignalLevel.NORMAL: ChecklistLevel.NORMAL,
    SignalLevel.CONTEXT_ONLY: ChecklistLevel.CONTEXT_ONLY,
    SignalLevel.UNKNOWN: ChecklistLevel.UNKNOWN,
}


def case_signals(referral: Referral, baseline: RuleBaseline | None = None) -> list[CaseSignal]:
    baseline = baseline or evaluate_baseline(referral)
    items = {item.citation.citation_id: item for item in evidence_items(referral)}
    markers = {marker.field: marker for marker in baseline.markers}
    signals = []
    for name in SIGNAL_FIELDS:
        item = items[referral.citation_id(name)]
        marker = markers.get(name)
        if item.value_status is not EvidenceValueStatus.PRESENT:
            level = ChecklistLevel.UNKNOWN
        elif marker is not None:
            level = _LEVELS[marker.level]
        elif name in _CHECKLIST_FLAGS:
            level = ChecklistLevel.ELEVATED if referral.flag(name) else ChecklistLevel.NORMAL
        else:
            level = ChecklistLevel.CONTEXT_ONLY
        cutoff = marker.cutoff if marker is not None else None
        signals.append(
            CaseSignal(
                field=name.value,
                label=item.label,
                value=item.value,
                value_status=item.value_status,
                level=level,
                watch_at=cutoff.watch if cutoff else None,
                elevated_at=cutoff.elevated if cutoff else None,
                citation_id=item.citation.citation_id,
            )
        )
    return signals
