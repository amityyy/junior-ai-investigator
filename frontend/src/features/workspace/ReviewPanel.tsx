import { useState, type FormEvent } from 'react'

import type { ApiClient } from '../../api/client'
import type { ApiRequestError } from '../../api/errors'
import type { CaseDetail, CaseReview, ReviewStatus } from '../../api/types'
import { formatUtc } from '../runtime/runtimeLabels'
import { HOLD_LABELS, STATUS_LABELS } from './labels'
import { ReasonChips } from './ReasonChips'
import { DECISION_REASONS } from './reasons'
import { toApiRequestError } from './useResource'
import { WriteError } from './WriteError'

type Decision = Exclude<ReviewStatus, 'not_started'>

const DECISIONS: readonly Decision[] = [
  'awaiting_evidence',
  'escalated_for_review',
  'no_further_siu_work',
]

function DecisionForm({
  client,
  caseDetail,
  review,
  suggested,
  onChanged,
  onRefresh,
}: {
  client: ApiClient
  caseDetail: CaseDetail
  review: CaseReview
  suggested?: Decision
  onChanged: () => void
  onRefresh: () => void
}) {
  // Start from the AI's suggested status, unless a safety limit blocks it.
  const [status, setStatus] = useState<Decision | null>(
    suggested === 'no_further_siu_work' && !review.closure.allowed ? null : (suggested ?? null),
  )
  const [reason, setReason] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<ApiRequestError | null>(null)
  const [saved, setSaved] = useState<string | null>(null)
  const closing = status === 'no_further_siu_work'
  // Disables the option to match the server; the server still refuses a blocked closure.
  const closureBlocked = !review.closure.allowed
  const missing = [
    ...(status ? [] : ['choose a status']),
    ...(reason.trim().length < 3 ? ['pick or write a reason'] : []),
    ...(closing && !confirmed ? ['tick the confirmation'] : []),
  ]

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!status) return
    setSaving(true)
    setError(null)
    setSaved(null)
    try {
      const record = await client.decideCase(caseDetail.case_id, {
        // The assessment on screen: the server refuses the save if it is no longer current.
        expected_assessment_id: caseDetail.current_assessment.ref.assessment_id,
        status,
        reason,
        source: 'case_detail',
        // Only a closure needs confirmation; other decisions always send false.
        confirmed: closing && confirmed,
      })
      setSaved(`Saved: ${STATUS_LABELS[record.status]}.`)
      setStatus(null)
      setReason('')
      setConfirmed(false)
      onChanged()
    } catch (caught) {
      setError(toApiRequestError(caught))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form id="case-decision" onSubmit={submit} aria-labelledby="decision-title">
      <h3 id="decision-title">Case decision</h3>
      <p className="muted">
        You decide the status. The AI's call is a recommendation; opening the case or asking a
        question never changes it.
      </p>
      {suggested && (
        <p>
          The AI's recommended action suggests <strong>{STATUS_LABELS[suggested]}</strong>. Keep
          it or choose another, with your reason.
        </p>
      )}
      <fieldset>
        <legend>Status</legend>
        {DECISIONS.map((option) => {
          const disabled = option === 'no_further_siu_work' && closureBlocked
          return (
            <label key={option} className={disabled ? 'disabled' : undefined}>
              <input
                type="radio"
                name="decision"
                value={option}
                checked={status === option}
                disabled={disabled}
                onChange={() => setStatus(option)}
              />{' '}
              {STATUS_LABELS[option]}
            </label>
          )
        })}
      </fieldset>
      {closureBlocked && (
        <div className="notice tone-warning">
          <p>
            <strong>No further SIU work is blocked</strong> until these are resolved:
          </p>
          <ul>
            {review.closure.blocking_holds.map((hold) => (
              <li key={hold.code}>
                {HOLD_LABELS[hold.code]}: {hold.message}
              </li>
            ))}
          </ul>
        </div>
      )}
      <label className="field">
        Reason
        <textarea
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          rows={3}
          required
          minLength={3}
        />
      </label>
      {status && <ReasonChips options={DECISION_REASONS[status]} value={reason} onPick={setReason} />}
      {closing && (
        <label>
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(event) => setConfirmed(event.target.checked)}
          />{' '}
          I confirm no further SIU work is needed on {caseDetail.case_id}.
        </label>
      )}
      <div className="actions">
        <button
          type="submit"
          disabled={missing.length > 0 || saving}
          aria-describedby={missing.length > 0 ? 'decision-hint' : undefined}
        >
          {saving ? 'Saving…' : 'Save decision'}
        </button>
        {missing.length > 0 && (
          <span id="decision-hint" className="muted small">
            To save: {missing.join(', ')}.
          </span>
        )}
      </div>
      {saved && (
        <p className="notice tone-positive" role="status">
          {saved}
        </p>
      )}
      {error && <WriteError error={error} onRefresh={onRefresh} />}
    </form>
  )
}

function NoteForm({
  client,
  caseId,
  onChanged,
}: {
  client: ApiClient
  caseId: string
  onChanged: () => void
}) {
  const [text, setText] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<ApiRequestError | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setSaving(true)
    setError(null)
    try {
      // No expected assessment: the server stamps the note with the current one.
      await client.addNote(caseId, text)
      setText('')
      onChanged()
    } catch (caught) {
      setError(toApiRequestError(caught))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form id="case-note" onSubmit={submit} aria-labelledby="note-title">
      <h3 id="note-title">Add a note</h3>
      <label className="field">
        Note (saved with a timestamp; does not change the status)
        <textarea value={text} onChange={(event) => setText(event.target.value)} rows={2} />
      </label>
      <div className="actions">
        <button type="submit" disabled={saving || text.trim().length === 0}>
          {saving ? 'Saving…' : 'Save note'}
        </button>
      </div>
      {error && <WriteError error={error} onRefresh={onChanged} />}
    </form>
  )
}

/** Notes, the human-owned decision and its history. The backend enforces every limit. */
export function ReviewPanel({
  client,
  caseDetail,
  review,
  suggested,
  onChanged,
  onRefresh,
  onOpenCitation,
}: {
  client: ApiClient
  caseDetail: CaseDetail
  review: CaseReview
  suggested?: Decision
  onChanged: () => void
  onRefresh: () => void
  onOpenCitation: (citationId: string) => void
}) {
  return (
    <section className="panel" aria-labelledby="review-title">
      <h2 id="review-title">Review</h2>
      <p>
        Status: <strong>{STATUS_LABELS[review.review_status]}</strong>
        {review.lane_override && (
          <span className="badge">Moved to Verify next: {review.lane_override.reason}</span>
        )}
      </p>
      <DecisionForm
        client={client}
        caseDetail={caseDetail}
        review={review}
        suggested={suggested}
        onChanged={onChanged}
        onRefresh={onRefresh}
      />
      <NoteForm client={client} caseId={caseDetail.case_id} onChanged={onChanged} />

      <h3>History</h3>
      {review.dispositions.length === 0 && review.notes.length === 0 ? (
        <p className="muted">No decisions or notes yet.</p>
      ) : (
        <ul className="history">
          {review.dispositions.map((record) => (
            <li key={record.disposition_id}>
              <strong>{STATUS_LABELS[record.status]}</strong> — {record.reason}
              <div className="muted">
                {record.decided_by}, {formatUtc(record.decided_at)}, based on{' '}
                <code>{record.assessment.assessment_id}</code>
                {record.source === 'quick_review' && ' (Quick review)'}
              </div>
              {record.second_look && <span className="badge tone-warning">Second look</span>}
            </li>
          ))}
          {review.notes.map((note) => (
            <li key={note.note_id}>
              <span className="badge">Investigator's report</span> {note.text}
              <div className="muted">
                {note.author}, {formatUtc(note.created_at)},{' '}
                <button
                  type="button"
                  className="link-button"
                  onClick={() => onOpenCitation(note.citation_id)}
                >
                  {note.citation_id}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
