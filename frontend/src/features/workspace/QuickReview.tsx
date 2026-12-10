import { useState } from 'react'

import type { ApiClient } from '../../api/client'
import type { ApiRequestError } from '../../api/errors'
import type { AssessmentRecord, QueueItem, QueueResponse } from '../../api/types'
import { ErrorNotice } from './ErrorNotice'
import { aiDisagreesWithRules, callLabel, HOLD_LABELS, LANE_LABELS, STATUS_LABELS } from './labels'
import { caseHref } from './routing'
import { toApiRequestError, useResource } from './useResource'
import { WriteError } from './WriteError'

function Check({ ok, children }: { ok: boolean; children: string }) {
  return (
    <li className={ok ? 'check-ok' : 'check-fail'}>
      <span aria-hidden="true">{ok ? '✓' : '✗'}</span> {children}
    </li>
  )
}

function QuickReviewCase({
  client,
  item,
  onHandled,
  onSkip,
  onRefreshQueue,
}: {
  client: ApiClient
  item: QueueItem
  onHandled: (message: string) => void
  onSkip: () => void
  onRefreshQueue: () => void
}) {
  const { resource, reload } = useResource(
    (signal) =>
      Promise.all([
        client.getReview(item.case_id, signal),
        client.getAssessment(item.case_id, item.assessment.ref.assessment_id, signal),
      ]).then(([review, detail]) => ({ review, record: detail.assessment })),
    item.case_id,
  )
  const [reason, setReason] = useState(
    `Reviewed in Quick review. AI call: ${callLabel(item.assessment)}. No safety limit applies.`,
  )
  const [moveReason, setMoveReason] = useState('')
  const [moving, setMoving] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<ApiRequestError | null>(null)
  // Both actions name the assessment shown in the queue, so a newer version is refused.
  const expected = item.assessment.ref.assessment_id

  async function run(action: () => Promise<string>) {
    setSaving(true)
    setError(null)
    try {
      onHandled(await action())
    } catch (caught) {
      setError(toApiRequestError(caught))
    } finally {
      setSaving(false)
    }
  }

  const confirm = () =>
    run(async () => {
      const record = await client.decideCase(item.case_id, {
        expected_assessment_id: expected,
        status: 'no_further_siu_work',
        reason,
        source: 'quick_review',
        confirmed: true,
      })
      return record.second_look
        ? `${item.case_id} closed and marked for a supervisor's second look.`
        : `${item.case_id} closed: no further SIU work.`
    })

  const move = () =>
    run(async () => {
      await client.moveToVerifyNext(item.case_id, {
        expected_assessment_id: expected,
        reason: moveReason,
      })
      return `${item.case_id} moved to Verify next.`
    })

  if (resource.status === 'loading') return <p role="status">Loading {item.case_id}…</p>
  if (resource.status === 'error') {
    return <ErrorNotice error={resource.error} title="Cannot load the case" onRetry={reload} />
  }
  const { review, record } = resource.data

  return (
    <article className="panel quick-case" aria-labelledby="quick-case-title">
      <h3 id="quick-case-title">
        <a href={caseHref(item.case_id)}>{item.case_id}</a>{' '}
        <span className="muted">· {item.care_type}</span>
      </h3>
      <p>
        <strong>{callLabel(item.assessment)}</strong>
        {item.assessment.confidence && ` · ${item.assessment.confidence} confidence`}
      </p>
      <p>{item.assessment.takeaway}</p>
      {record.draft && <p className="muted">{record.draft.confidence_reason}</p>}

      <h4>What was checked</h4>
      <ul className="checklist">
        <Check ok={review.quick_review_eligible}>No safety hold keeps it out of Quick review</Check>
        <Check ok={review.closure.allowed}>The safety limits allow closing it</Check>
        <Check ok={!aiDisagreesWithRules(item)}>The AI and the rule baseline agree</Check>
      </ul>

      <h4>The case against closing</h4>
      <CaseAgainstClosing record={record} />
      {/* The supplied file never says why a case was referred, so this is always true. */}
      <p>We do not know why the original system flagged this case.</p>

      <label className="field">
        Closure reason
        <textarea value={reason} onChange={(event) => setReason(event.target.value)} rows={3} />
      </label>
      <div className="actions">
        <button
          type="button"
          onClick={confirm}
          disabled={saving || !review.quick_review_eligible || reason.trim().length < 3}
        >
          Confirm: no further SIU work
        </button>
        <button type="button" onClick={() => setMoving(true)} disabled={saving}>
          Move to Verify next
        </button>
        <button type="button" onClick={onSkip} disabled={saving}>
          Skip
        </button>
      </div>
      {moving && (
        <div className="move-form">
          <label className="field">
            Why does it need a closer look?
            <textarea
              value={moveReason}
              onChange={(event) => setMoveReason(event.target.value)}
              rows={2}
            />
          </label>
          <button type="button" onClick={move} disabled={saving || moveReason.trim().length < 3}>
            Move it
          </button>
        </div>
      )}
      {error && <WriteError error={error} onRefresh={onRefreshQueue} />}
    </article>
  )
}

/** The strongest concerning explanation the AI considered, and why it ranked it lower. */
function CaseAgainstClosing({ record }: { record: AssessmentRecord }) {
  const concern = record.draft?.hypotheses.find((hypothesis) => hypothesis.kind === 'concerning')
  if (!record.draft || !concern) {
    return <p>The AI did not name a concerning explanation for this case.</p>
  }
  return (
    <>
      <p>
        <strong>Strongest concern considered:</strong> {concern.explanation}
      </p>
      <p>
        <strong>Why it ranked lower:</strong> {record.draft.case_against.text}
      </p>
      <p className="muted">The record that would settle it: {concern.deciding_record}</p>
    </>
  )
}

/** Says why a case the investigator looks for is not in Quick review. */
function WhyNotHere({ queue }: { queue: QueueResponse }) {
  const [query, setQuery] = useState('')
  const caseId = query.trim().toUpperCase()
  const item = queue.items.find((entry) => entry.case_id === caseId)
  let answer: string | null = null
  if (caseId && !item) answer = `${caseId} is not in this batch.`
  else if (item && item.lane !== 'quick_review') {
    const holds = item.holds.map((hold) => `${HOLD_LABELS[hold.code]}: ${hold.message}`)
    answer = `${item.case_id} is in ${LANE_LABELS[item.lane]}, not Quick review.${
      holds.length ? ` Safety holds: ${holds.join(' ')}` : ''
    }`
  } else if (item && item.review_status !== 'not_started') {
    answer = `${item.case_id} is already reviewed: ${STATUS_LABELS[item.review_status]}.`
  } else if (item) answer = `${item.case_id} is waiting in Quick review.`
  return (
    <div className="lookup">
      <label className="field">
        Why isn't a case here?
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Case ID, e.g. C1001"
        />
      </label>
      {answer && (
        <p role="status">
          {answer}{' '}
          {item && <a href={caseHref(item.case_id)}>Open {item.case_id}</a>}
        </p>
      )}
    </div>
  )
}

/** One Quick review case at a time. Closing is never done in bulk. */
export function QuickReview({
  client,
  queue,
  onRefreshQueue,
}: {
  client: ApiClient
  queue: QueueResponse
  onRefreshQueue: () => void
}) {
  const [handled, setHandled] = useState<Record<string, string>>({})
  const [skipped, setSkipped] = useState<string[]>([])
  const [lastMessage, setLastMessage] = useState<string | null>(null)
  // Handled cases leave the list at once, without waiting for the queue to reload;
  // skipped cases still count as waiting.
  const waiting = queue.items.filter(
    (item) =>
      item.lane === 'quick_review' && item.review_status === 'not_started' && !handled[item.case_id],
  )
  const remaining = waiting.filter((item) => !skipped.includes(item.case_id))
  const current = remaining[0] ?? null

  return (
    <section className="panel" aria-labelledby="quick-title">
      <h2 id="quick-title">Quick review</h2>
      <p className="muted">
        Likely false positives that pass every safety limit. Cases with a safety hold never appear
        here. {waiting.length} waiting.
      </p>
      <WhyNotHere queue={queue} />
      {lastMessage && (
        <p className="notice tone-positive" role="status">
          {lastMessage}
        </p>
      )}
      {current ? (
        <QuickReviewCase
          key={current.case_id}
          client={client}
          item={current}
          onHandled={(message) => {
            setHandled((value) => ({ ...value, [current.case_id]: message }))
            setLastMessage(message)
          }}
          onSkip={() => setSkipped((value) => [...value, current.case_id])}
          onRefreshQueue={onRefreshQueue}
        />
      ) : (
        <p>
          {waiting.length > 0
            ? 'You skipped the remaining cases.'
            : 'No cases are waiting in Quick review.'}
        </p>
      )}
    </section>
  )
}
