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

/** What each call means. Code checks that the call matches the risk level and the AI's
 *  best-fit explanation, so the same reading of a case always gets the same label. */
export const CALL_MEANING: Record<TriageCall, string> = {
  likely_false_positive: 'Low risk, and an innocent explanation fits best.',
  needs_verification: 'A record decides between an innocent and a concerning explanation.',
  likely_genuine_concern: 'High risk, and no innocent explanation accounts for the main signals.',
}

/** Confidence in the triage call, never a probability of fraud. */
export const CONFIDENCE_MEANING: Record<NonNullable<AssessmentSummary['confidence']>, string> = {
  high: 'the signals point clearly one way; no single record would move the risk level',
  medium: 'one specific record could move the risk level by one step',
  low: 'the signals conflict, the call rests on one signal, or a needed value is missing',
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
  low_call_with_billing_flag: 'Low call with a billing flag',
}

export function callLabel(assessment: AssessmentSummary): string {
  if (assessment.ref.kind === 'rules_only_fallback') {
    return 'Rules-only fallback (AI draft unavailable)'
  }
  return assessment.triage_call ? CALL_LABELS[assessment.triage_call] : 'No call'
}

/** Cases a person should read before trusting the call: a Low call held because a billing flag
 *  is set, or a call the AI itself made with low confidence. Both come from the backend. */
export function needsJudgment(item: Pick<QueueItem, 'assessment' | 'holds'>): boolean {
  return (
    item.holds.some((hold) => hold.code === 'low_call_with_billing_flag') ||
    item.assessment.confidence === 'low'
  )
}

type Thread = Draft['concern_threads'][number]
const STRENGTH_ORDER: Thread['strength'][] = ['strong', 'moderate', 'weak']

/** The AI's concern threads, strongest first; the risk level follows the first. */
export function threadsByStrength(record: AssessmentRecord): Thread[] {
  const threads = record.draft?.concern_threads ?? []
  return [...threads].sort(
    (a, b) => STRENGTH_ORDER.indexOf(a.strength) - STRENGTH_ORDER.indexOf(b.strength),
  )
}

export const strongestThread = (record: AssessmentRecord): Thread | undefined =>
  threadsByStrength(record)[0]

export const STRENGTH_LABELS: Record<Thread['strength'], string> = {
  strong: 'Strong',
  moderate: 'Moderate',
  weak: 'Weak',
}

export function formatCents(cents: number): string {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(cents / 100)
}

/** The supplied claim amount in cents. The API sends it as a decimal string, e.g. "47846.00". */
export function claimAmountCents(item: EvidenceItem | undefined): number | null {
  if (item?.value_status !== 'present' || typeof item.value === 'boolean') return null
  const dollars = Number(item.value)
  return Number.isFinite(dollars) ? Math.round(dollars * 100) : null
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

export type CaseSignal = QueueItem['signals'][number]
export type SignalUse = CaseSignal['ai_use']

/** Short names for supplied fields, used in signal rows and citation chips. */
const FIELD_NAMES: Record<string, string> = {
  case_id: 'Case ID',
  claim_number: 'Claim number',
  claim_date: 'Claim date',
  care_type: 'Care type',
  claim_amount_usd: 'Claim amount',
  state: 'State',
  duplicate_service_billed: 'Duplicate billing',
  service_overlap_other_provider: 'Overlap with another provider',
  weekly_visit_frequency: 'Visits per week',
  member_provider_distance_miles: 'Distance to provider',
  weekend_billing_ratio: 'Weekend billing',
  [PEER_FIELD]: 'Billing vs. peers',
  round_dollar_billing_ratio: 'Round-dollar billing',
  shared_contact_with_provider: 'Shared contact',
  recent_policy_change_flag: 'Recent policy change',
  prior_claims_last_12mo: 'Prior claims, 12 months',
}

/** Column heads for the queue's side-by-side signal view. */
export const SIGNAL_HEADS: Record<string, string> = {
  duplicate_service_billed: 'Duplicate',
  service_overlap_other_provider: 'Overlap',
  weekly_visit_frequency: 'Visits',
  member_provider_distance_miles: 'Distance',
  weekend_billing_ratio: 'Weekend',
  [PEER_FIELD]: 'vs. peers',
  round_dollar_billing_ratio: 'Round $',
  shared_contact_with_provider: 'Contact',
  recent_policy_change_flag: 'Policy',
  prior_claims_last_12mo: 'Prior',
}

export const fieldOf = (citationId: string) => citationId.split(':').at(-1) ?? citationId
export const fieldName = (field: string) => FIELD_NAMES[field] ?? field.replaceAll('_', ' ')

/** A supplied value in plain words: ratios as shares, distance in miles, and the peer field as a
 *  signed difference (143 means 143% above the peer average, never 143% of it). */
export function formatValue(
  field: string,
  value: EvidenceItem['value'],
  status: EvidenceItem['value_status'] = 'present',
): string {
  if (status === 'missing') return 'Missing'
  if (status === 'invalid') return `Invalid (${String(value)})`
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (typeof value === 'number') {
    if (field === PEER_FIELD) {
      return value === 0 ? 'Equal' : `${Math.abs(value)}% ${value > 0 ? 'above' : 'below'}`
    }
    if (field === 'weekend_billing_ratio' || field === 'round_dollar_billing_ratio') {
      return `${Math.round(value * 100)}%`
    }
    if (field === 'member_provider_distance_miles') return `${value} mi`
    if (field === 'weekly_visit_frequency') return `${value} a week`
    return String(value)
  }
  if (field === 'claim_amount_usd' && value !== null) {
    const dollars = Number(value)
    if (Number.isFinite(dollars)) return formatCents(Math.round(dollars * 100))
  }
  return String(value)
}

export const signalValue = (signal: CaseSignal) =>
  formatValue(signal.field, signal.value, signal.value_status)

/** How the current AI assessment used a signal. There are no fixed cutoffs: this is the AI's
 *  own reading of the value in its care setting. */
export const USE_LABELS: Record<SignalUse, string> = {
  drives_call: 'Drives the call',
  supports: 'Supports',
  discounted: 'Discounted',
  not_weighed: 'Not weighed',
}

const SETTING_NAMES: Record<string, string> = {
  adult_day: 'adult day',
  in_home: 'in-home',
  residential: 'residential',
}

/** Where a value sits among referred cases of the same care setting, in words. Facts from code,
 *  e.g. "Higher than 14 of 18 other in-home cases · median 6 a week". */
export function positionText(signal: CaseSignal): string {
  const context = signal.context
  if (signal.value_status !== 'present' || !context) return 'Needs checking'
  const setting = context.care_setting ? `${SETTING_NAMES[context.care_setting]} ` : ''
  if (context.kind === 'flag') {
    return `Set on ${context.set_cases ?? 0} of ${context.compared_cases} ${setting}cases`
  }
  const others = context.compared_cases - 1
  const lower = context.cases_lower ?? 0
  const higher = context.cases_higher ?? 0
  const where =
    others <= 0
      ? `Only ${setting}case`
      : higher === 0
        ? `Highest of ${context.compared_cases} ${setting}cases`
        : lower === 0
          ? `Lowest of ${context.compared_cases} ${setting}cases`
          : `Higher than ${lower} of ${others} other ${setting}cases`
  const median = context.median === null ? '' : ` · median ${formatValue(signal.field, context.median)}`
  return `${where}${median}`
}

/** One color per AI use, shared by the queue cells, the case rows and the Quick review tiles. */
export function cellClass(signal: CaseSignal): string {
  if (signal.value_status !== 'present') return 'level-unknown'
  switch (signal.ai_use) {
    case 'drives_call':
      return 'level-elevated'
    case 'supports':
      return 'level-watch'
    case 'discounted':
      return 'level-context_only'
    case 'not_weighed':
      return 'level-normal'
  }
}
