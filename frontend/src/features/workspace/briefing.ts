import type { Lane, QueueResponse, ReviewStatus, TriageCall } from '../../api/types'
import { aiDisagreesWithRules, LANE_ORDER } from './labels'

export interface PatternGroup {
  tag: string
  caseIds: string[]
}

export interface DataProblem {
  caseIds: string[]
  message: string
}

/** Everything on the morning briefing, computed from the prepared queue with no model call. */
export interface Briefing {
  generatedAt: string
  caseCount: number
  calls: Record<TriageCall, number>
  fallbacks: number
  lanes: Record<Lane, number>
  disagreements: string[]
  patterns: PatternGroup[]
  dataProblems: DataProblem[]
  progress: Record<ReviewStatus, number>
}

export function computeBriefing(queue: QueueResponse): Briefing {
  const calls: Record<TriageCall, number> = {
    likely_false_positive: 0,
    needs_verification: 0,
    likely_genuine_concern: 0,
  }
  const progress: Record<ReviewStatus, number> = {
    not_started: 0,
    awaiting_evidence: 0,
    escalated_for_review: 0,
    no_further_siu_work: 0,
  }
  const lanes = Object.fromEntries(LANE_ORDER.map((lane) => [lane, 0])) as Record<Lane, number>
  for (const count of queue.lane_counts) lanes[count.lane] = count.count

  let fallbacks = 0
  const patterns = new Map<string, string[]>()
  const problems = new Map<string, DataProblem>()
  for (const item of queue.items) {
    // A fallback has no AI call, so it is counted apart from the three calls.
    if (item.assessment.ref.kind === 'rules_only_fallback') fallbacks += 1
    else if (item.assessment.triage_call) calls[item.assessment.triage_call] += 1
    progress[item.review_status] += 1
    for (const tag of item.pattern_tags) {
      patterns.set(tag, [...(patterns.get(tag) ?? []), item.case_id])
    }
    for (const hold of item.holds) {
      // Disagreements have their own section, so they are not repeated as data problems.
      if (hold.code === 'ai_rules_disagreement') continue
      // Linked cases share one problem, so a repeated claim number is listed once.
      const caseIds = [item.case_id, ...hold.related_case_ids].sort()
      const key = `${hold.code}:${caseIds.join(',')}`
      if (!problems.has(key)) problems.set(key, { caseIds, message: hold.message })
    }
  }

  return {
    generatedAt: queue.batch.generated_at,
    caseCount: queue.items.length,
    calls,
    fallbacks,
    lanes,
    disagreements: queue.items.filter(aiDisagreesWithRules).map((item) => item.case_id),
    patterns: [...patterns].map(([tag, caseIds]) => ({ tag, caseIds })),
    dataProblems: [...problems.values()],
    progress,
  }
}
