import type { ChatMessage } from '../../api/types'

// Raw citation IDs (E:C1006:field, K:..., D:..., N:...) stay behind the source buttons.
const RAW_ID = /\s*\(?`?\b[EDKN]:[A-Za-z0-9_.:-]+`?\)?/g

/** Reply text without raw citation IDs; the IDs stay on the source buttons. */
export const readable = (text: string) => text.replace(RAW_ID, '').replace(/\s+([.,;:])/g, '$1')

// A source the AI could not check is shown only when the question or answer is about it.
const SOURCE_TOPICS: Partial<Record<string, RegExp>> = {
  payments: /payment|paid|pay |reversal|refund|void|remit/i,
  policy: /policy|coverage|benefit|plan of care|care plan|authori[sz]/i,
  investigation_history: /history|prior investigation|previous investigation|past case/i,
  documents: /upload|attach|document|invoice|service log|attendance/i,
}

export function relevantGaps(message: ChatMessage, question: string): ChatMessage['sources_checked'] {
  const text = `${question} ${message.text} ${message.suggested_step ?? ''}`
  return message.sources_checked.filter(
    (s) => s.status !== 'available' && (SOURCE_TOPICS[s.kind]?.test(text) ?? false),
  )
}
