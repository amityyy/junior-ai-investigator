import { useState } from 'react'

import type { ApiClient } from '../../api/client'
import type { ApiRequestError } from '../../api/errors'
import type {
  AssessmentRecord,
  AssessmentSummary,
  CaseDetail,
  CaseReview,
  LabeledFinding,
  SourceAvailability,
} from '../../api/types'
import { formatUtc } from '../runtime/runtimeLabels'
import { citationLabels } from './citations'
import {
  ACTION_LABELS,
  CALL_LABELS,
  CALL_MEANING,
  callLabel,
  CONFIDENCE_MEANING,
  evidenceValue,
  fieldName,
  reasonText,
  RISK_LABELS,
  SOURCE_LABELS,
  STRENGTH_LABELS,
  threadsByStrength,
} from './labels'
import { signalGuideHref } from './routing'
import { SignalRows } from './signals'
import { toApiRequestError } from './useResource'
import { WriteError } from './WriteError'

type Draft = NonNullable<AssessmentRecord['draft']>
type OpenCitation = (citationId: string) => void

export function Cites({
  ids,
  labels,
  onOpen,
}: {
  ids: readonly string[]
  labels: Map<string, string>
  onOpen: OpenCitation
}) {
  if (ids.length === 0) return null
  return (
    <span className="cites">
      {ids.map((id) => (
        <button key={id} type="button" className="citation" title={id} onClick={() => onOpen(id)}>
          {labels.get(id) ?? id}
        </button>
      ))}
    </span>
  )
}

function FindingRow({
  client,
  caseId,
  assessmentId,
  finding,
  decision,
  canDecide,
  labels,
  onOpen,
  onChanged,
  onRefresh,
}: {
  client: ApiClient
  caseId: string
  assessmentId: string
  finding: LabeledFinding
  decision: CaseReview['finding_decisions'][number] | undefined
  canDecide: boolean
  labels: Map<string, string>
  onOpen: OpenCitation
  onChanged: () => void
  onRefresh: () => void
}) {
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<ApiRequestError | null>(null)

  async function save(verdict: 'accepted' | 'rejected') {
    setSaving(true)
    setError(null)
    try {
      await client.decideFinding(caseId, finding.finding_id, {
        expected_assessment_id: assessmentId,
        verdict,
        reason: verdict === 'rejected' ? reason : null,
      })
      setRejecting(false)
      setReason('')
      onChanged()
    } catch (caught) {
      setError(toApiRequestError(caught))
    } finally {
      setSaving(false)
    }
  }

  const state = decision?.verdict ?? 'pending'
  return (
    <li className={`finding finding-${state}`}>
      <div className="finding-head">
        <p>{finding.text}</p>
        {canDecide && (
          <div className="finding-actions">
            {/* Accepting twice adds nothing; rejecting again is allowed with a new reason. */}
            <button
              type="button"
              onClick={() => save('accepted')}
              disabled={saving || decision?.verdict === 'accepted'}
            >
              Accept
            </button>
            <button type="button" onClick={() => setRejecting(true)} disabled={saving}>
              Reject…
            </button>
          </div>
        )}
      </div>
      <div className="finding-meta">
        <span className={`badge verdict-badge verdict-badge-${state}`}>
          {state === 'accepted' ? 'Accepted' : state === 'rejected' ? 'Rejected' : 'Pending'}
        </span>
        <span className="badge">{SOURCE_LABELS[finding.label]}</span>
        <Cites ids={finding.evidence.map((ref) => ref.citation_id)} labels={labels} onOpen={onOpen} />
      </div>
      {decision && (
        <p className={`verdict verdict-${decision.verdict} small`} role="status">
          {decision.verdict === 'accepted' ? 'Accepted' : `Rejected: ${decision.reason ?? ''}`}
          <span className="muted">
            {' '}
            ({decision.decided_by}, {formatUtc(decision.decided_at)})
          </span>
        </p>
      )}
      {rejecting && (
        <div className="move-form">
          <label className="field">
            Why is this interpretation wrong?
            <textarea value={reason} onChange={(event) => setReason(event.target.value)} rows={2} />
          </label>
          <button
            type="button"
            onClick={() => save('rejected')}
            disabled={saving || reason.trim().length < 3}
          >
            Reject finding
          </button>
        </div>
      )}
      {error && <WriteError error={error} onRefresh={onRefresh} />}
    </li>
  )
}

function VersionChange({
  versions,
  current,
}: {
  versions: AssessmentSummary[]
  current: AssessmentSummary
}) {
  const previous = versions.filter((v) => v.ref.version < current.ref.version).at(-1)
  if (!previous) return null
  return (
    <div className="notice tone-warning version-change" role="note">
      <strong>
        Changed since v{previous.ref.version}: {callLabel(previous)} (
        {RISK_LABELS[previous.risk_level]}) → {callLabel(current)} ({RISK_LABELS[current.risk_level]})
      </strong>
      <p>Before: {previous.takeaway}</p>
      <p className="muted small">
        Verdicts on v{previous.ref.version}'s findings do not carry over: review this version's
        findings, and reconsider any decision based on the earlier version.
      </p>
    </div>
  )
}

/** The investigator's accept/reject on each AI interpretation, next to the evidence it cites. */
function FindingsSection({
  client,
  record,
  review,
  current,
  labels,
  onOpen,
  onChanged,
  onRefresh,
}: {
  client: ApiClient
  record: AssessmentRecord
  review: CaseReview | null
  current: boolean
  labels: Map<string, string>
  onOpen: OpenCitation
  onChanged: () => void
  onRefresh: () => void
}) {
  const caseId = record.summary.ref.case_id
  const assessmentId = record.summary.ref.assessment_id
  // Finding IDs restart per version, so only verdicts on the version on screen count.
  const decisions = new Map(
    (review && current ? review.finding_decisions : []).map((item) => [item.finding_id, item]),
  )
  const pending = record.findings.filter((f) => !decisions.has(f.finding_id)).length

  return (
    <section className="panel" aria-labelledby="findings-title">
      <div className="panel-header">
        <h2 id="findings-title">Findings to confirm</h2>
        {record.findings.length > 0 && (
          <span className="muted small">
            {pending} of {record.findings.length} pending
          </span>
        )}
      </div>
      {record.findings.length === 0 ? (
        <p className="muted">
          {record.draft
            ? 'This assessment has no findings to confirm.'
            : 'The rules-only fallback makes no findings; it only applies a counting rule.'}
        </p>
      ) : (
        <>
          <p className="muted small">
            The AI's interpretations of the data. Accept or reject each; a rejection needs a
            reason. Accepted findings go into the records request, and verdicts inform any
            reassessment. They never change the case status or the supplied values.
          </p>
          <ul className="finding-list">
            {record.findings.map((finding) => (
              <FindingRow
                key={finding.finding_id}
                client={client}
                caseId={caseId}
                assessmentId={assessmentId}
                finding={finding}
                decision={decisions.get(finding.finding_id)}
                canDecide={review !== null && current}
                labels={labels}
                onOpen={onOpen}
                onChanged={onChanged}
                onRefresh={onRefresh}
              />
            ))}
          </ul>
        </>
      )}
    </section>
  )
}

function unknownSource(source: SourceAvailability): string {
  if (source.reason_code === 'not_connected') return 'not connected'
  if (source.reason_code === 'not_supplied') return 'nothing supplied yet'
  return source.status === 'empty' ? 'no matching records' : 'could not be read'
}

/** What was checked before the investigator saw the draft, and what nobody has checked yet. */
function TrustCard({ record, detail }: { record: AssessmentRecord; detail: CaseDetail }) {
  const { draft, summary, guidance, versions } = record
  const unchecked = detail.sources.filter((source) => source.status !== 'available')
  const guidanceNote =
    guidance.status === 'available'
      ? `${guidance.passages.length} public guidance passage${guidance.passages.length === 1 ? '' : 's'}${
          guidance.mode === 'keyword_only' ? ' (keyword search)' : ''
        }`
      : `no public guidance (${reasonText(guidance.reason_code ?? guidance.status)})`

  return (
    <section className="panel trust" aria-labelledby="trust-title">
      <h2 id="trust-title">Trust and limits</h2>
      {/* Warnings and the confidence stay visible; how the draft was checked folds away. */}
      <ul className="trust-list">
        {!draft && (
          <li className="trust-warn">
            <strong>
              AI draft unavailable ({reasonText(summary.fallback_reason ?? 'unknown')}).
            </strong>{' '}
            This is the labeled rules-only fallback: a simple counting rule's band and fixed first
            steps, with no AI reasoning.
          </li>
        )}
        {summary.confidence && (
          <li>
            <strong>
              {summary.confidence[0]!.toUpperCase() + summary.confidence.slice(1)} confidence
            </strong>{' '}
            in this triage call ({CONFIDENCE_MEANING[summary.confidence]}), not a probability of
            fraud. {draft && <span className="muted">{draft.confidence_reason}</span>}
          </li>
        )}
        {unchecked.length > 0 && (
          <li className="trust-warn">
            <strong>Not checked, so unknown rather than clean:</strong>{' '}
            {unchecked.map((s) => `${s.display_name} (${unknownSource(s)})`).join(', ')}.
          </li>
        )}
      </ul>
      <details className="inline-details">
        <summary>How this assessment was made and checked</summary>
        <ul className="trust-list">
          {summary.triage_call && (
            <li>
              <strong>{CALL_LABELS[summary.triage_call]}:</strong>{' '}
              {CALL_MEANING[summary.triage_call]}
            </li>
          )}
          {draft && (
            <li className="trust-ok">
              <strong>Checked in code before you saw it.</strong> Every finding, step, signal
              weight and concern thread cites this case's own data, every number matches the
              referral file, the risk level follows the strongest thread, every set duplicate or
              overlap flag is read in a thread, and nothing states fraud, intent or a claim denial.
              A draft that fails is retried once with the problems listed, then replaced by the
              rules-only fallback.
            </li>
          )}
          {draft && (
            <li>
              <strong>No fixed cutoffs.</strong> The AI judged each value by where it sits among
              referred cases of the same care setting, and read every case with the same{' '}
              <a href={signalGuideHref()}>signal guide</a>
              {versions.signal_guide_id ? ` (${versions.signal_guide_id})` : ''}, which it wrote
              from this queue's facts before assessing any case.
            </li>
          )}
        </ul>
        <p className="muted small meta-line">
          {record.model ? `Drafted by ${record.model}` : 'Rules-only fallback'},{' '}
          {formatUtc(record.generated_at)} · prompt {versions.prompt_version} · {guidanceNote}
        </p>
      </details>
    </section>
  )
}

/** How the AI combined the signals: each thread is a group read together as one possible
 *  concern, with its innocent explanation and the record that settles it. The risk level
 *  follows the strongest thread. */
function ConcernThreads({
  record,
  labels,
  onOpen,
}: {
  record: AssessmentRecord
  labels: Map<string, string>
  onOpen: OpenCitation
}) {
  return (
    <section className="threads" aria-labelledby="threads-title">
      <h3 id="threads-title">How the AI combined the signals</h3>
      <ul>
        {threadsByStrength(record).map((thread) => (
          <li key={thread.title} className={`thread thread-${thread.strength}`}>
            <p className="thread-head">
              <span className={`badge thread-badge thread-${thread.strength}`}>
                {STRENGTH_LABELS[thread.strength]}
              </span>{' '}
              <strong>{thread.title}</strong>
              <span className="muted small"> · {thread.signals.map(fieldName).join(' + ')}</span>
            </p>
            <p>{thread.reading}</p>
            <p className="small">
              <span className="muted">Innocent explanation:</span> {thread.innocent_explanation}
            </p>
            <p className="small">
              <span className="muted">Settled by:</span> {thread.deciding_record}
            </p>
            <Cites ids={thread.evidence_ids} labels={labels} onOpen={onOpen} />
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Overview: the case on one screen. What the data shows and how the AI weighed it, what to
 *  confirm, what to do next, and how far to rely on it. */
export function OverviewTab({
  client,
  record,
  detail,
  review,
  current,
  versions,
  onOpenCitation,
  onReviewChanged,
  onRefresh,
}: {
  client: ApiClient
  record: AssessmentRecord
  detail: CaseDetail
  review: CaseReview | null
  current: boolean
  versions: AssessmentSummary[]
  onOpenCitation: OpenCitation
  onReviewChanged: () => void
  onRefresh: () => void
}) {
  const labels = citationLabels(record)
  const { draft, summary } = record

  return (
    <>
      <section className="panel overview" aria-labelledby="summary-title">
        <h2 id="summary-title" className="visually-hidden">
          Summary
        </h2>
        <VersionChange versions={versions} current={summary} />
        <p className="lead">{summary.takeaway}</p>
        {draft && <ConcernThreads record={record} labels={labels} onOpen={onOpenCitation} />}
        <section className="signal-details" aria-labelledby="key-signals-title">
          <h3 id="key-signals-title">Key signals</h3>
          <p className="muted small">
            The signals the AI relied on, with each value and where it sits among same-setting
            cases. Open a row for the AI's reason.
          </p>
          <SignalRows
            signals={detail.signals}
            weighting={draft?.signal_weighting ?? []}
            onOpen={onOpenCitation}
          />
        </section>
      </section>

      <FindingsSection
        client={client}
        record={record}
        review={review}
        current={current}
        labels={labels}
        onOpen={onOpenCitation}
        onChanged={onReviewChanged}
        onRefresh={onRefresh}
      />

      <section className="panel" aria-labelledby="next-title">
        <h2 id="next-title">
          Next steps
          {draft && (
            <span className="h3-note"> · {ACTION_LABELS[draft.recommended_action.action_type]}</span>
          )}
        </h2>
        <ol className="steps">
          {record.steps.map((step, index) => (
            <li key={index}>
              {step.text}
              {step.required_by_hold && (
                <span className="badge tone-warning">Required by a safety hold</span>
              )}
            </li>
          ))}
        </ol>
        {draft && (
          <p className="small">
            <strong>Would change the call:</strong> {draft.what_would_change_my_mind}
          </p>
        )}
      </section>

      <TrustCard record={record} detail={detail} />
    </>
  )
}

/** The draft's overall case for and against a concern, shown under the best-ranked hypothesis
 *  of the matching kind, so each argument sits next to the explanation it supports. */
function caseArgument(draft: Draft, index: number) {
  const hypothesis = draft.hypotheses[index]!
  const firstOfKind = draft.hypotheses.findIndex((h) => h.kind === hypothesis.kind) === index
  if (!firstOfKind) return null
  return hypothesis.kind === 'legitimate'
    ? { label: 'Case against a concern', ...draft.case_against }
    : { label: 'Case for a concern', ...draft.case_for }
}

/** Reasoning: the AI's full argument for anyone checking its work, and the raw supplied data. */
export function ReasoningTab({
  record,
  detail,
  onOpenCitation,
}: {
  record: AssessmentRecord
  detail: CaseDetail
  onOpenCitation: OpenCitation
}) {
  const labels = citationLabels(record)
  const { draft, guidance } = record

  return (
    <>
      <section className="panel" aria-labelledby="explanations-title">
        <h2 id="explanations-title">Competing hypotheses</h2>
        {draft ? (
          <>
            <p className="muted small">
              Possible explanations the AI raised, best fit first. None is verified; the record
              under each one would decide it.
            </p>
            <ol className="hypotheses">
              {draft.hypotheses.map((hypothesis, index) => {
                const argument = caseArgument(draft, index)
                return (
                  <li key={index}>
                    <span className={`badge hypothesis-${hypothesis.kind}`}>
                      {hypothesis.kind === 'legitimate' ? 'Legitimate' : 'Concerning'}
                    </span>{' '}
                    {hypothesis.explanation}
                    {argument && (
                      <div className="small hypothesis-argument">
                        <span className="muted">{argument.label}: </span>
                        {argument.text}{' '}
                        <Cites ids={argument.evidence_ids} labels={labels} onOpen={onOpenCitation} />
                      </div>
                    )}
                    <div className="muted small">
                      The record that would decide it: {hypothesis.deciding_record}
                    </div>
                    {hypothesis.evidence_for.length + hypothesis.evidence_against.length > 0 && (
                      <div className="small hypothesis-evidence">
                        {hypothesis.evidence_for.length > 0 && (
                          <span>
                            For:{' '}
                            <Cites
                              ids={hypothesis.evidence_for}
                              labels={labels}
                              onOpen={onOpenCitation}
                            />
                          </span>
                        )}
                        {hypothesis.evidence_against.length > 0 && (
                          <span>
                            Against:{' '}
                            <Cites
                              ids={hypothesis.evidence_against}
                              labels={labels}
                              onOpen={onOpenCitation}
                            />
                          </span>
                        )}
                      </div>
                    )}
                  </li>
                )
              })}
            </ol>
          </>
        ) : (
          <p className="notice tone-warning">
            AI draft unavailable ({reasonText(record.summary.fallback_reason ?? 'unknown')}). This
            is the labeled rules-only fallback: there are no competing hypotheses.
          </p>
        )}
      </section>

      <section className="panel" aria-labelledby="guidance-title">
        <h2 id="guidance-title">Public guidance used</h2>
        <p className="muted small">
          Public CMS and HHS-OIG passages, retrieved by search before the AI ran. They explain how
          to check a signal; they never prove a fact about this case and are not binding policy for
          a private long-term care insurer.
        </p>
        {guidance.status === 'available' ? (
          <>
            {draft?.verification_guidance.map((link) => (
              <p key={`${link.observation_id}-${link.passage_id}`}>
                {link.effect}{' '}
                <Cites
                  ids={[link.observation_id, link.passage_id]}
                  labels={labels}
                  onOpen={onOpenCitation}
                />
              </p>
            ))}
            {draft?.guidance_not_used_reason && (
              <p className="muted small">Not used: {draft.guidance_not_used_reason}</p>
            )}
            <details className="inline-details">
              <summary>
                {guidance.passages.length} passage{guidance.passages.length === 1 ? '' : 's'}{' '}
                retrieved
                {guidance.mode === 'keyword_only' &&
                  ` · Keyword search only (${reasonText(guidance.reason_code ?? 'unknown')})`}
              </summary>
              <div>
                {guidance.passages.map((passage) => (
                  <button
                    key={passage.passage_id}
                    type="button"
                    className="citation"
                    onClick={() => onOpenCitation(passage.citation_id)}
                  >
                    {labels.get(passage.citation_id)}
                  </button>
                ))}
              </div>
            </details>
          </>
        ) : (
          <p className="muted small">
            No public guidance was retrieved ({reasonText(guidance.reason_code ?? guidance.status)}).
          </p>
        )}
      </section>

      <section className="panel" aria-labelledby="fields-title">
        <h2 id="fields-title">Supplied data</h2>
        <details className="inline-details">
          <summary>All {detail.evidence.length} fields, exactly as in the referral file</summary>
          <table className="evidence-table">
            <tbody>
              {detail.evidence.map((item) => (
                <tr key={item.citation.citation_id}>
                  <th scope="row">{item.label}</th>
                  <td className={item.value_status === 'present' ? undefined : 'value-problem'}>
                    {evidenceValue(item)}
                  </td>
                  <td className="cell-action">
                    <button
                      type="button"
                      className="citation"
                      title={item.citation.citation_id}
                      onClick={() => onOpenCitation(item.citation.citation_id)}
                    >
                      Source
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      </section>
    </>
  )
}
