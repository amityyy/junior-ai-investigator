import { describe, expect, it } from 'vitest'

import { examples } from '../../test/examples'
import { computeBriefing } from './briefing'
import { citationLabels, parseCitation } from './citations'
import { parseRoute, routeHref } from './routing'
import { caseStarters } from './starters'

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
    // C9002's call was made with low confidence, so it is read before its call is trusted.
    expect(briefing.judgment).toEqual(['C9002'])
    const shared = briefing.dataProblems.filter((problem) => problem.message.includes('Claim'))
    expect(shared.map((problem) => problem.caseIds)).toEqual([['C9002', 'C9003']])
  })
})

describe('routing', () => {
  it('round-trips every view and ignores malformed case IDs', () => {
    for (const route of [
      { view: 'briefing' as const },
      { view: 'quick-review' as const },
      { view: 'case' as const, caseId: 'C9002', tab: 'overview' as const },
      { view: 'case' as const, caseId: 'C9002', tab: 'decision' as const },
      { view: 'queue' as const, filter: { lane: 'verify_next' as const, judgment: true } },
      { view: 'signal-guide' as const },
    ]) {
      expect(parseRoute(routeHref(route))).toEqual(route)
    }
    expect(parseRoute('#/cases/..%2Fsecret').view).toBe('briefing')
  })

  it('opens links to the old case sections where their content now lives', () => {
    const tab = (hash: string) => {
      const route = parseRoute(hash)
      return route.view === 'case' ? route.tab : null
    }
    expect(tab('#/cases/C9002/evidence')).toBe('reasoning')
    expect(tab('#/cases/C9002/findings')).toBe('overview')
    expect(tab('#/cases/C9002/history')).toBe('decision')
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

describe('citationLabels', () => {
  it('reads peer billing as a signed difference and ratios as shares, whatever label was saved', () => {
    const { assessment } = examples.assessmentDetailFixture
    const saved = {
      ...assessment,
      summary: {
        ...assessment.summary,
        citations: [
          {
            case_id: 'C9002',
            citation_id: 'E:C9002:amount_vs_peer_avg_pct',
            kind: 'E' as const,
            label: 'Billing vs. peer average (%): 50.0',
          },
        ],
      },
    }

    const labels = citationLabels(saved)

    expect(labels.get('E:C9002:amount_vs_peer_avg_pct')).toBe('Billing vs. peers: 50% above')
    expect(labels.get('E:C9002:weekend_billing_ratio')).toBe('Weekend billing: 40%')
    expect(labels.get('K:test-compare-lines')).toBe('Test publisher: Section 1')
  })
})

describe('caseStarters', () => {
  const { assessment } = examples.assessmentDetailFixture
  const signals = examples.caseDetailFixture.signals

  it('asks about this case: its risk, a set flag and its strongest concern', () => {
    const questions = caseStarters(assessment, signals)
    expect(questions[0]).toBe(`Why is this ${assessment.summary.risk_level} risk?`)
    expect(questions).toContain('Could the duplicate or overlap be a correction?')
    expect(questions).toContain(`What would rule out "${assessment.draft!.concern_threads[0]!.title}"?`)
    expect(questions.length).toBeLessThanOrEqual(4)
  })

  it('skips the flag question when no duplicate or overlap flag is set', () => {
    const quiet = signals.map((s) =>
      s.field === 'duplicate_service_billed' || s.field === 'service_overlap_other_provider'
        ? { ...s, value: 0 }
        : s,
    )
    expect(caseStarters(assessment, quiet)).not.toContain(
      'Could the duplicate or overlap be a correction?',
    )
  })
})
