import type { AssessmentRecord } from '../../api/types'
import { fieldName, fieldOf, formatValue } from './labels'

export type ParsedCitation =
  | { kind: 'E'; caseId: string; field: string }
  | { kind: 'D'; caseId: string; documentId: string; page: number }
  | { kind: 'K'; passageId: string }
  | { kind: 'N'; caseId: string; noteId: string }

/** Mirrors the backend's citation ID formats so the panel knows where each one opens. */
export function parseCitation(id: string): ParsedCitation | null {
  // `extra` catches IDs with too many parts, which are rejected rather than guessed at.
  const [kind, first, second, third, extra] = id.split(':')
  if (!first || extra !== undefined) return null
  switch (kind) {
    case 'E':
      return second && third === undefined ? { kind, caseId: first, field: second } : null
    case 'D': {
      const page = /^p([1-9][0-9]*)$/.exec(third ?? '')
      return second && page?.[1]
        ? { kind, caseId: first, documentId: second, page: Number(page[1]) }
        : null
    }
    case 'K':
      return second === undefined ? { kind, passageId: first } : null
    case 'N':
      return second && third === undefined ? { kind, caseId: first, noteId: second } : null
    default:
      return null
  }
}

export const documentPageCitation = (caseId: string, documentId: string, page: number) =>
  `D:${caseId}:${documentId}:p${page}`

/** "U.S. Department of Health and Human Services, Office of Inspector General (HHS OIG)" reads
 *  as "HHS OIG" on a chip; the citation panel still shows the full publisher. */
const shortPublisher = (publisher: string) => /\(([^)]+)\)/.exec(publisher)?.[1] ?? publisher

/** Readable labels for every citation ID the assessment can mention. Labels saved with the
 *  assessment are only a fallback: case evidence reads the same way as the signal rows
 *  ("Billing vs. peers: 143% above") and guidance names its publisher briefly. */
export function citationLabels(record: AssessmentRecord): Map<string, string> {
  const labels = new Map<string, string>()
  for (const entry of [...record.findings, ...record.steps]) {
    for (const ref of entry.evidence) labels.set(ref.citation_id, ref.label)
  }
  for (const ref of record.summary.citations) labels.set(ref.citation_id, ref.label)
  for (const page of record.document_pages) {
    labels.set(page.citation.citation_id, `${page.citation.label} (investigator-supplied)`)
  }
  for (const passage of record.guidance.passages) {
    labels.set(
      passage.citation_id,
      `${shortPublisher(passage.source.publisher)}: ${passage.heading ?? passage.locator}`,
    )
  }
  for (const item of record.evidence) {
    const field = fieldOf(item.citation.citation_id)
    labels.set(
      item.citation.citation_id,
      `${fieldName(field)}: ${formatValue(field, item.value, item.value_status)}`,
    )
  }
  return labels
}
