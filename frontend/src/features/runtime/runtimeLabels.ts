import type { AssessmentBatchRead, BatchProvenance, LiveAIStatus } from '../../api/types'

export type Tone = 'neutral' | 'positive' | 'warning' | 'danger'

export interface StatusLine {
  title: string
  detail: string
  tone: Tone
}

/** One label per provenance, so replayed, generated and test data are never confused. */
export const PROVENANCE_LABELS: Record<BatchProvenance, string> = {
  replay: 'Replay of AI-generated drafts',
  generated: 'AI-generated batch',
  fixture: 'Test fixtures — not AI output',
}

/** Deterministic, timezone-explicit timestamp such as `2026-01-15 08:00 UTC`. */
export function formatUtc(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return `${date.toISOString().slice(0, 16).replace('T', ' ')} UTC`
}

function plural(count: number, singular: string, pluralForm = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : pluralForm}`
}

export function describeAssessments(read: AssessmentBatchRead): StatusLine {
  if (read.status === 'available' && read.data) {
    const batch = read.data
    if (batch.provenance === 'fixture') {
      return {
        title: PROVENANCE_LABELS.fixture,
        detail: `Hand-written development data for ${plural(batch.case_count, 'case')}. Do not treat it as an assessment.`,
        tone: 'warning',
      }
    }
    const model = batch.model ? ` with ${batch.model}` : ''
    return {
      title: PROVENANCE_LABELS[batch.provenance],
      detail:
        `Generated ${formatUtc(batch.generated_at)}${model}: ` +
        `${plural(batch.ai_draft_count, 'AI draft')}, ` +
        `${plural(batch.rules_only_fallback_count, 'rules-only fallback')}.`,
      tone: 'positive',
    }
  }
  if (read.status === 'error') {
    return {
      title: 'Assessments could not be loaded',
      detail: `The assessment batch failed to load (${read.reason_code ?? 'unknown reason'}).`,
      tone: 'danger',
    }
  }
  if (read.status === 'empty') {
    return {
      title: 'No assessments in this batch',
      detail: 'The batch loaded but contains no cases.',
      tone: 'neutral',
    }
  }
  return {
    title: 'No assessments loaded',
    detail:
      'No assessment batch has been prepared yet. The queue appears once assessments are generated or a replay is loaded.',
    tone: 'neutral',
  }
}

export function describeLiveAI(status: LiveAIStatus): StatusLine {
  if (status.enabled) {
    return {
      title: 'Live AI on',
      detail: `Chat and reassessment use ${status.model ?? 'the configured model'}.`,
      tone: 'positive',
    }
  }
  const savedWork = 'Saved assessments and human review still work.'
  switch (status.reason_code) {
    case 'missing_api_key':
      return {
        title: 'Live AI off',
        detail: `Set OPENAI_API_KEY and OPENAI_MODEL on the backend to enable chat and reassessment. ${savedWork}`,
        tone: 'neutral',
      }
    case 'missing_model':
      return {
        title: 'Live AI off',
        detail: `OPENAI_API_KEY is set but OPENAI_MODEL is not. Set the model on the backend to enable chat and reassessment. ${savedWork}`,
        tone: 'neutral',
      }
    default:
      return {
        title: 'Live AI off',
        detail: `Live AI is unavailable (${status.reason_code ?? 'unknown reason'}). ${savedWork}`,
        tone: 'neutral',
      }
  }
}
