import { describe, expect, it } from 'vitest'

import { examples } from '../../test/examples'
import { computeBriefing } from './briefing'
import { parseCitation } from './citations'
import { parseRoute, routeHref } from './routing'

describe('computeBriefing', () => {
  it('counts calls, lanes and progress from the queue and links shared claim numbers once', () => {
    const briefing = computeBriefing(examples.queueFixture)

    expect(briefing.calls).toEqual({
      likely_false_positive: 1,
      needs_verification: 1,
      likely_genuine_concern: 1,
    })
    expect(briefing.fallbacks).toBe(1)
    expect(briefing.lanes).toEqual({ priority_review: 1, verify_next: 2, quick_review: 1 })
    expect(briefing.progress).toMatchObject({
      not_started: 2,
      awaiting_evidence: 1,
      no_further_siu_work: 1,
    })
    expect(briefing.disagreements).toEqual(['C9002'])
    const shared = briefing.dataProblems.filter((problem) => problem.message.includes('Claim'))
    expect(shared.map((problem) => problem.caseIds)).toEqual([['C9002', 'C9003']])
    expect(briefing.patterns).toEqual([{ tag: 'All four flags', caseIds: ['C9001'] }])
  })
})

describe('routing', () => {
  it('round-trips every view and ignores malformed case IDs', () => {
    for (const route of [
      { view: 'briefing' as const },
      { view: 'quick-review' as const },
      { view: 'case' as const, caseId: 'C9002', tab: 'overview' as const },
      { view: 'case' as const, caseId: 'C9002', tab: 'history' as const },
      { view: 'queue' as const, filter: { lane: 'verify_next' as const, disagreements: true } },
    ]) {
      expect(parseRoute(routeHref(route))).toEqual(route)
    }
    expect(parseRoute('#/cases/..%2Fsecret').view).toBe('briefing')
  })
})

describe('parseCitation', () => {
  it('opens each citation kind and rejects malformed IDs', () => {
    expect(parseCitation('D:C9002:doc-1:p2')).toEqual({
      kind: 'D',
      caseId: 'C9002',
      documentId: 'doc-1',
      page: 2,
    })
    expect(parseCitation('K:cms-rac-0091-description')).toEqual({
      kind: 'K',
      passageId: 'cms-rac-0091-description',
    })
    expect(parseCitation('D:C9002:doc-1:p0')).toBeNull()
    expect(parseCitation('X:C9002:field')).toBeNull()
  })
})
