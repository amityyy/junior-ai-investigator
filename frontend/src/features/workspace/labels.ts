import type {
  AssessmentRecord,
  AssessmentSummary,
  CaseHold,
  EvidenceItem,
  Lane,
  LabeledStep,
  QueueItem,
  ReviewStatus,
  RiskLevel,
  TriageCall,
} from '../../api/types'

type Draft = NonNullable<AssessmentRecord['draft']>
type ActionType = Draft['recommended_action']['action_type']
type SignalWeight = Draft['signal_weighting'][number]['weight']

export const LANE_ORDER: readonly Lane[] = ['priority_review', 'verify_next', 'quick_review']

export const LANE_LABELS: Record<Lane, string> = {
  priority_review: 'Priority review',
  verify_next: 'Verify next',
  quick_review: 'Quick review',
}

export const STATUS_LABELS: Record<ReviewStatus, string> = {
  not_started: 'Not started',
  awaiting_evidence: 'Awaiting evidence',
  escalated_for_review: 'Escalated for review',
  no_further_siu_work: 'No further SIU work',
}

export const CALL_LABELS: Record<TriageCall, string> = {
  likely_false_positive: 'Likely false positive',
  needs_verification: 'Needs verification',
  likely_genuine_concern: 'Likely genuine concern',
}

export const WEIGHT_LABELS: Record<SignalWeight, string> = {
  drives_call: 'Drives the call',
  supports: 'Supports',
  discounted: 'Discounted',
}

export const SOURCE_LABELS: Record<LabeledStep['label'], string> = {
  source_backed: 'Source-backed',
  from_the_data: 'From the data',
  prototype_assumption: 'Prototype assumption',
}

export const ACTION_LABELS: Record<ActionType, string> = {
  escalate_for_review: 'Escalate for review',
  request_records: 'Request records',
  complete_review: 'Complete review',
}

/** The status each recommended action suggests. The investigator can always choose another. */
export const SUGGESTED_STATUS: Record<ActionType, Exclude<ReviewStatus, 'not_started'>> = {
  escalate_for_review: 'escalated_for_review',
  request_records: 'awaiting_evidence',
  complete_review: 'no_further_siu_work',
}

/** Turns a backend reason code such as `embedding_not_configured` into plain words. */
export const reasonText = (code: string) => code.replaceAll('_', ' ')

/** Review priority, not a fraud probability. */
export const RISK_LABELS: Record<RiskLevel, string> = {
  high: 'High',
  moderate: 'Moderate',
  low: 'Low',
  uncertain: 'Uncertain',
}

export const HOLD_LABELS: Record<CaseHold['code'], string> = {
  shared_claim_number: 'Shared claim number',
  missing_required_input: 'Input needs checking',
  ai_rules_disagreement: 'AI and rule checklist disagree',
}

export function callLabel(assessment: AssessmentSummary): string {
  if (assessment.ref.kind === 'rules_only_fallback') {
    return 'Rules-only fallback (AI draft unavailable)'
  }
  return assessment.triage_call ? CALL_LABELS[assessment.triage_call] : 'No call'
}

/** Compares two values the backend reports; it does not re-run any triage rule. */
export function aiDisagreesWithRules(
  item: Pick<QueueItem, 'assessment' | 'rule_baseline_risk' | 'holds'>,
): boolean {
  if (item.holds.some((hold) => hold.code === 'ai_rules_disagreement')) return true
  // A rules-only fallback is the rule baseline, so it cannot disagree with it.
  return (
    item.assessment.ref.kind === 'ai_draft' && item.assessment.risk_level !== item.rule_baseline_risk
  )
}

export function formatCents(cents: number): string {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(cents / 100)
}

const PEER_FIELD = 'amount_vs_peer_avg_pct'

/** Plain reading of a supplied value. The peer field is a signed percent above or below average. */
export function evidenceValue(item: EvidenceItem): string {
  if (item.value_status === 'missing') return 'Missing — needs checking'
  if (item.value_status === 'invalid') return `Invalid: ${String(item.value)}`
  if (typeof item.value === 'boolean') return item.value ? 'Yes' : 'No'
  if (item.citation.citation_id.endsWith(`:${PEER_FIELD}`) && typeof item.value === 'number') {
    return item.value >= 0
      ? `${item.value}% above peer average`
      : `${Math.abs(item.value)}% below peer average`
  }
  return String(item.value)
}
