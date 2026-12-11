import type { QueueItem, ReviewStatus } from '../../api/types'
import { type CaseSignal, fieldName, signalValue } from './labels'

type Decision = Exclude<ReviewStatus, 'not_started'>

/** Starting points for the case decision. The investigator still saves the reason as theirs
 *  and can edit it; nothing is filled in until they pick one. */
export const DECISION_REASONS: Record<Decision, readonly string[]> = {
  awaiting_evidence: [
    'Not decided yet: I asked for the records in the records request.',
    'Not decided yet: I need the payment history first.',
  ],
  escalated_for_review: [
    'I agree with the AI: this needs a full investigation.',
    'The records I reviewed do not match what was billed.',
  ],
  no_further_siu_work: [
    'I agree with the AI: low risk, nothing more to do.',
    'The records I reviewed match what was billed.',
  ],
}

export const MOVE_REASONS: readonly string[] = [
  'I disagree with the AI: a signal looks more serious than it judged.',
  'I disagree with the AI: I need records before closing this.',
  'I disagree with the AI: the reason not to close still stands.',
]

const relied = (signal: CaseSignal) =>
  signal.ai_use === 'drives_call' || signal.ai_use === 'supports'

const inSentence = (name: string) => name.charAt(0).toLowerCase() + name.slice(1)

/** Short closure reasons for one Quick review case. Each says plainly that the investigator
 *  agrees with the AI's low-risk call; the first names up to two of this case's own values, so
 *  a picked reason still records what was checked. */
export function closureReasons(item: QueueItem): string[] {
  const checked = item.signals.filter(relied).slice(0, 2)
  const first = checked.length
    ? `I agree with the AI: low risk. I checked ${checked
        .map((signal) => `${inSentence(fieldName(signal.field))} (${signalValue(signal)})`)
        .join(' and ')}; a normal explanation fits.`
    : 'I agree with the AI: low risk. Nothing in the data stands out.'
  return [
    first,
    // A Low call on a set duplicate or overlap flag is held out of Quick review.
    'I agree with the AI: low risk. No duplicate or overlapping billing, no safety hold.',
    'I agree with the AI: low risk. The reason not to close does not hold up.',
  ]
}
