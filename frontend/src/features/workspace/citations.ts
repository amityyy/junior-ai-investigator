import type { AssessmentRecord } from '../../api/types'

export type ParsedCitation =
  | { kind: 'E'; caseId: string; field: string }
  | { kind: 'D'; caseId: string; documentId: string; page: number }
  | { kind: 'K'; passageId: string }
  | { kind: 'N'; caseId: string; noteId: string }
  | { kind: 'P'; caseId: string; conclusionId: string }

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
    case 'P':
      return second && third === undefined ? { kind, caseId: first, conclusionId: second } : null
    default:
      return null
  }
}

export const documentPageCitation = (caseId: string, documentId: string, page: number) =>
  `D:${caseId}:${documentId}:p${page}`

/** Readable labels for every citation ID the assessment can mention. */
export function citationLabels(record: AssessmentRecord): Map<string, string> {
  const labels = new Map<string, string>()
  for (const item of record.evidence) labels.set(item.citation.citation_id, item.label)
  for (const passage of record.guidance.passages) {
    labels.set(passage.citation_id, `${passage.source.publisher}: ${passage.heading ?? passage.locator}`)
  }
  for (const entry of [...record.findings, ...record.steps]) {
    for (const ref of entry.evidence) labels.set(ref.citation_id, ref.label)
  }
  for (const ref of record.summary.citations) labels.set(ref.citation_id, ref.label)
  return labels
}
