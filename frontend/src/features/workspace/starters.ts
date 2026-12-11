import type { AssessmentRecord } from '../../api/types'
import { type CaseSignal, strongestThread } from './labels'

const flagSet = (signals: CaseSignal[], field: string) =>
  signals.some((s) => s.field === field && s.value_status === 'present' && Boolean(s.value))

/** Questions for Ask this case, built from this case's assessment rather than a fixed list. */
export function caseStarters(record: AssessmentRecord, signals: CaseSignal[]): string[] {
  const risk = record.summary.risk_level
  const thread = strongestThread(record)
  const questions = [`Why is this ${risk} risk?`]
  if (flagSet(signals, 'duplicate_service_billed') || flagSet(signals, 'service_overlap_other_provider')) {
    questions.push('Could the duplicate or overlap be a correction?')
  }
  if (thread) questions.push(`What would rule out "${thread.title}"?`)
  questions.push(risk === 'low' ? 'What would make this case not low risk?' : 'What should I check first?')
  questions.push("What can't be checked from this app?")
  return questions.slice(0, 4)
}
