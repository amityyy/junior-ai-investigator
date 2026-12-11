import type { ChatMessage } from '../../api/types'

// A citation ID such as E:C1006:duplicate_service_billed or D:C1006:doc-1:p1. It may contain
// dots but never ends with one, so a sentence's full stop is not taken as part of the ID.
const ID = String.raw`\b[EDKN]:[A-Za-z0-9_:-]+(?:\.[A-Za-z0-9_:-]+)*`
// A parenthesised list of IDs only repeats the sources, which are listed under Sources.
const ID_LIST = new RegExp(String.raw`\s*\((?:\s*\x60?${ID}\x60?\s*(?:[,;]|and)?)+\s*\)`, 'g')
const INLINE_ID = new RegExp(String.raw`\x60?(${ID})\x60?`, 'g')

/** Reply text without raw citation IDs: a list in brackets is dropped, and an ID used as a word
 *  in the sentence becomes its readable label ("Duplicate service billed: yes"). */
export function readable(text: string, labels: ReadonlyMap<string, string> = new Map()): string {
  return text
    .replace(ID_LIST, '')
    .replace(INLINE_ID, (_, id: string) => labels.get(id) ?? '')
    .replace(/\s+([.,;:)])/g, '$1')
    .replace(/[ \t]{2,}/g, ' ')
    .trim()
}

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
