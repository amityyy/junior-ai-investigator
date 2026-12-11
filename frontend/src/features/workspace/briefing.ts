import type { Lane, QueueResponse, ReviewStatus, TriageCall } from '../../api/types'
import { LANE_ORDER, needsJudgment } from './labels'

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
  /** Low calls held for a billing flag, and calls made with low confidence. */
  judgment: string[]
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
  const problems = new Map<string, DataProblem>()
  for (const item of queue.items) {
    // A fallback has no AI call, so it is counted apart from the three calls.
    if (item.assessment.ref.kind === 'rules_only_fallback') fallbacks += 1
    else if (item.assessment.triage_call) calls[item.assessment.triage_call] += 1
    progress[item.review_status] += 1
    for (const hold of item.holds) {
      // Held Low calls have their own section, so they are not repeated as data problems.
      if (hold.code === 'low_call_with_billing_flag') continue
      // Linked cases share one problem, so a repeated claim number is listed once. Its message
      // names every case in the group, so it reads the same whichever case it came from.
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
    judgment: queue.items.filter(needsJudgment).map((item) => item.case_id),
    dataProblems: [...problems.values()],
    progress,
  }
}
