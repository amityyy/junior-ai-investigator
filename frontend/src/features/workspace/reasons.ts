import type { QueueItem, ReviewStatus } from '../../api/types'
import { type CaseSignal, fieldName, positionText, signalValue } from './labels'

type Decision = Exclude<ReviewStatus, 'not_started'>

/** Starting points for the case decision. The investigator still saves the reason as theirs
 *  and can edit it; nothing is filled in until they pick one. */
export const DECISION_REASONS: Record<Decision, readonly string[]> = {
  awaiting_evidence: [
    'Requested the records in the records request; waiting for them before deciding.',
    'Payment and reversal history is needed before deciding.',
  ],
  escalated_for_review: [
    'The flagged signals and accepted findings need a full investigation.',
    'Records reviewed do not support what was billed.',
  ],
  no_further_siu_work: [
    'Checked the supplied values and the case against closing; no further SIU work is needed.',
    'Records reviewed support what was billed.',
  ],
}

export const MOVE_REASONS: readonly string[] = [
  'A signal looks more serious than the AI weighed it.',
  'Records are needed before this can be closed.',
  'The case against closing is not ruled out by the supplied data.',
]

// What the AI weighed: a signal it relied on, or one it discounted with a reason.
const weighed = (signal: CaseSignal) => signal.ai_use !== 'not_weighed'

const inSentence = (name: string) => name.charAt(0).toLowerCase() + name.slice(1)

/** Closure reasons for one Quick review case. The first names this case's own values and where
 *  they sit among same-setting cases, so a picked reason still records what was checked. */
export function closureReasons(item: QueueItem): string[] {
  const read = item.signals.filter(weighed)
  const checked = read.length
    ? `Checked ${read
        .map(
          (signal) =>
            `${inSentence(fieldName(signal.field))} ${signalValue(signal)} (${inSentence(positionText(signal))})`,
        )
        .join(', ')} against the AI's reasons; the innocent explanation fits the supplied data.`
    : 'Checked the supplied values: no flag set and nothing the AI relied on as a concern.'
  return [
    checked,
    'Read the case against closing; nothing in the supplied data supports it.',
    // A Low call on a set duplicate or overlap flag is held out of Quick review.
    'No duplicate or overlap flag is set, and there is no safety hold.',
  ]
}
