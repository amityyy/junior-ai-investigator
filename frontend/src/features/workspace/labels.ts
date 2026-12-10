import type {
  AssessmentSummary,
  CaseHold,
  Lane,
  QueueItem,
  ReviewStatus,
  RiskLevel,
  TriageCall,
} from '../../api/types'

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
  ai_rules_disagreement: 'AI and rules disagree',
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
