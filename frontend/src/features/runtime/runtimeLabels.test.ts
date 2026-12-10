import { describe, expect, it } from 'vitest'

import type { AssessmentBatchRead, LiveAIStatus } from '../../api/types'
import { examples } from '../../test/examples'
import { describeAssessments, describeLiveAI, formatUtc, PROVENANCE_LABELS } from './runtimeLabels'

const replayBatch: AssessmentBatchRead = {
  status: 'available',
  source_id: 'assessment_batch',
  reason_code: null,
  data: {
    batch_id: 'replay_1',
    provenance: 'replay',
    generated_at: '2026-01-15T08:00:00Z',
    case_count: 50,
    ai_draft_count: 49,
    rules_only_fallback_count: 1,
    model: 'model-x',
  },
}

describe('describeAssessments', () => {
  it('says plainly when no batch is loaded', () => {
    const line = describeAssessments(examples.runtimeNotReady.assessments)

    expect(line.title).toBe('No assessments loaded')
    expect(line.tone).toBe('neutral')
  })

  it('labels a replay with when, which model and how many fallbacks', () => {
    const line = describeAssessments(replayBatch)

    expect(line.title).toBe('Replay of AI-generated drafts')
    expect(line.detail).toBe(
      'Generated 2026-01-15 08:00 UTC with model-x: 49 AI drafts, 1 rules-only fallback.',
    )
  })

  it('distinguishes a locally generated batch from a replay', () => {
    const generated = { ...replayBatch, data: { ...replayBatch.data!, provenance: 'generated' as const } }

    expect(describeAssessments(generated).title).toBe('AI-generated batch')
  })

  it('never presents fixtures as AI output', () => {
    const line = describeAssessments(examples.runtimeFixture.assessments)

    expect(line.title).toBe(PROVENANCE_LABELS.fixture)
    expect(line.title).toContain('not AI output')
    expect(line.tone).toBe('warning')
  })

  it('flags a batch that failed to load', () => {
    const line = describeAssessments({
      status: 'error',
      source_id: 'assessment_batch',
      reason_code: 'read_failed',
      data: null,
    })

    expect(line.tone).toBe('danger')
    expect(line.detail).toContain('read_failed')
  })
})

describe('describeLiveAI', () => {
  it.each<[LiveAIStatus, string]>([
    [{ enabled: true, model: 'model-x', reason_code: null }, 'Chat and reassessment use model-x.'],
    [{ enabled: false, model: null, reason_code: 'missing_api_key' }, 'Set OPENAI_API_KEY and OPENAI_MODEL'],
    [{ enabled: false, model: null, reason_code: 'missing_model' }, 'OPENAI_MODEL is not'],
  ])('explains %o', (status, expected) => {
    expect(describeLiveAI(status).detail).toContain(expected)
  })

  it('reminds the user that saved work does not need live AI', () => {
    expect(describeLiveAI(examples.runtimeNotReady.live_ai).detail).toContain(
      'Saved assessments and human review still work.',
    )
  })
})

describe('formatUtc', () => {
  it('formats in UTC regardless of the browser timezone', () => {
    expect(formatUtc('2026-01-15T03:00:00-05:00')).toBe('2026-01-15 08:00 UTC')
  })

  it('returns unparseable input unchanged', () => {
    expect(formatUtc('not a date')).toBe('not a date')
  })
})
