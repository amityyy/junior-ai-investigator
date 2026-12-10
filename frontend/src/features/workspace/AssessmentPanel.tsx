import { useState } from 'react'

import type { ApiClient } from '../../api/client'
import type { ApiRequestError } from '../../api/errors'
import type {
  AssessmentRecord,
  AssessmentSummary,
  CaseDetail,
  CaseReview,
  LabeledFinding,
} from '../../api/types'
import { formatUtc } from '../runtime/runtimeLabels'
import { citationLabels } from './citations'
import {
  ACTION_LABELS,
  callLabel,
  evidenceValue,
  reasonText,
  RISK_LABELS,
  SOURCE_LABELS,
  WEIGHT_LABELS,
} from './labels'
import { caseHref } from './routing'
import { toApiRequestError } from './useResource'
import { WriteError } from './WriteError'

type Draft = NonNullable<AssessmentRecord['draft']>
type OpenCitation = (citationId: string) => void

/** One related referral and why it is shown. Related means a shared claim or flag pattern only. */
export interface RelatedCase {
  caseId: string
  reason: string
}

function Cites({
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

// The call's citations, case facts first; the rest fold away so the summary stays short.
function BasedOn({
  ids,
  labels,
  onOpen,
}: {
  ids: string[]
  labels: Map<string, string>
  onOpen: OpenCitation
}) {
  const [all, setAll] = useState(false)
  if (ids.length === 0) return null
  const ordered = [...ids].sort((a, b) => Number(a.startsWith('K:')) - Number(b.startsWith('K:')))
  const shown = all ? ordered : ordered.slice(0, 5)
  return (
    <p className="based-on">
      <span className="muted small">Based on</span>
      <Cites ids={shown} labels={labels} onOpen={onOpen} />
      {ordered.length > shown.length && (
        <button type="button" className="link-button small" onClick={() => setAll(true)}>
          +{ordered.length - shown.length} more
        </button>
      )}
    </p>
  )
}

function FindingRow({
  client,
  caseId,
  assessmentId,
  finding,
  decision,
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
        <span className={`badge verdict-badge verdict-badge-${state}`}>
          {state === 'accepted' ? 'Accepted' : state === 'rejected' ? 'Rejected' : 'Pending'}
        </span>
      </div>
      <div>
        <span className="badge">{SOURCE_LABELS[finding.label]}</span>
        <Cites ids={finding.evidence.map((ref) => ref.citation_id)} labels={labels} onOpen={onOpen} />
      </div>
      {decision && (
        <p className={`verdict verdict-${decision.verdict}`} role="status">
          {decision.verdict === 'accepted' ? 'Accepted' : `Rejected: ${decision.reason ?? ''}`}
          <span className="muted">
            {' '}
            ({decision.decided_by}, {formatUtc(decision.decided_at)})
          </span>
        </p>
      )}
      <div className="actions">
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

/** Overview tab: what the AI concluded, why, what is uncertain and what to do next. */
export function OverviewTab({
  record,
  detail,
  versions,
  related,
  onOpenCitation,
}: {
  record: AssessmentRecord
  detail: CaseDetail
  versions: AssessmentSummary[]
  related: RelatedCase[]
  onOpenCitation: OpenCitation
}) {
  const labels = citationLabels(record)
  const { draft, summary } = record
  const values = new Map(detail.evidence.map((item) => [item.citation.citation_id, item]))
  const signal = (name: string) => {
    const item = values.get(`E:${detail.case_id}:${name}`)
    const label = item?.label ?? name.replaceAll('_', ' ')
    return item ? `${label}: ${evidenceValue(item)}` : label
  }
  const weights = draft?.signal_weighting ?? []
  const drivers = weights.filter((w) => w.weight === 'drives_call')
  const supports = weights.filter((w) => w.weight === 'supports')
  const discounted = weights.filter((w) => w.weight === 'discounted')
  const alternative = draft?.hypotheses.find((h) => h.kind === 'legitimate')
  const missing = detail.sources.filter((source) => source.status !== 'available')

  return (
    <section className="panel overview" aria-labelledby="overview-title">
      <h2 id="overview-title" className="visually-hidden">
        Overview
      </h2>
      <VersionChange versions={versions} current={summary} />

      <div className="overview-summary">
        <h3>Executive summary</h3>
        <p className="lead">{summary.takeaway}</p>
        <BasedOn
          ids={summary.citations.map((ref) => ref.citation_id)}
          labels={labels}
          onOpen={onOpenCitation}
        />
      </div>

      <div className="overview-grid">
        <div className="overview-card">
          <h3>Key risk drivers</h3>
          {drivers.length + supports.length === 0 ? (
            <p className="muted small">No AI signal weighting (rules-only fallback).</p>
          ) : (
            <ul className="driver-list">
              {[...drivers, ...supports].map((w) => (
                <li key={w.signal} className={`driver driver-${w.weight}`}>
                  <span className={`badge weight-${w.weight}`}>{WEIGHT_LABELS[w.weight]}</span>
                  {signal(w.signal)}
                </li>
              ))}
            </ul>
          )}
          {discounted.length > 0 && (
            <p className="muted small">
              Discounted: {discounted.map((w) => w.signal.replaceAll('_', ' ')).join(', ')}
            </p>
          )}
        </div>

        <div className="overview-card">
          <h3>Uncertainty</h3>
          <p className="small">
            <strong>
              {summary.confidence ? `${summary.confidence} confidence` : 'No confidence'}
            </strong>{' '}
            <span className="muted">in this triage recommendation (not a probability of fraud).</span>
          </p>
          {draft && <p className="small">{draft.confidence_reason}</p>}
          {missing.length > 0 && (
            <p className="small">
              <strong>Missing evidence:</strong>{' '}
              {missing.map((s) => s.display_name).join(', ')}. Unknown, not clean.
            </p>
          )}
        </div>

        <div className="overview-card">
          <h3>Strongest alternative explanation</h3>
          {alternative ? (
            <>
              <p className="small">{alternative.explanation}</p>
              <p className="muted small">
                Not yet verified. The record that would decide it: {alternative.deciding_record}
              </p>
            </>
          ) : (
            <p className="muted small">None proposed.</p>
          )}
        </div>

        <div className="overview-card next-card">
          <h3>
            Recommended next step
            {draft && (
              <span className="h3-note"> · {ACTION_LABELS[draft.recommended_action.action_type]}</span>
            )}
          </h3>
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
            <p className="muted small">
              <strong>Would change the call:</strong> {draft.what_would_change_my_mind}
            </p>
          )}
        </div>
      </div>

      {related.length > 0 && (
        <>
          <h3>Related referrals</h3>
          <ul className="related-list">
            {related.map((item) => (
              <li key={item.caseId}>
                <a className="case-chip" href={caseHref(item.caseId)}>
                  {item.caseId}
                </a>
                <span className="muted small">{item.reason}</span>
              </li>
            ))}
          </ul>
          <p className="muted small">
            Related by a shared claim number or the same flag pattern only. No provider or member
            identifiers are supplied, so no network is inferred.
          </p>
        </>
      )}
    </section>
  )
}

/** Evidence tab, AI part: how each signal was weighed, the rule cross-check and public guidance. */
export function EvidenceAnalysis({
  record,
  onOpenCitation,
}: {
  record: AssessmentRecord
  onOpenCitation: OpenCitation
}) {
  const labels = citationLabels(record)
  const { draft, rule_comparison: rules, guidance } = record

  return (
    <>
      {draft && (
        <section className="panel" aria-labelledby="weighting-title">
          <h2 id="weighting-title">How the AI weighed each signal</h2>
          <table className="evidence-table weighting-table">
            <tbody>
              {draft.signal_weighting.map((item) => (
                <tr key={item.signal}>
                  <th scope="row">
                    {item.signal.replaceAll('_', ' ')}
                    <div>
                      <span className={`badge weight-${item.weight}`}>
                        {WEIGHT_LABELS[item.weight]}
                      </span>
                    </div>
                  </th>
                  <td>
                    {item.reason}{' '}
                    <Cites ids={item.evidence_ids} labels={labels} onOpen={onOpenCitation} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <section className="panel" aria-labelledby="crosscheck-title">
        <h2 id="crosscheck-title">Rule checklist cross-check</h2>
        <p className="muted small">
          The AI's risk level sets the lane. A fixed checklist of cutoffs scores the same supplied
          signals as a consistency check: agreement is not independent proof, and a difference
          means read the AI's reasons before deciding.
        </p>
        <p className={rules.agrees ? '' : 'notice tone-warning'}>
          {rules.agrees
            ? `Same band: ${RISK_LABELS[rules.baseline_risk]}.`
            : `The checklist says ${RISK_LABELS[rules.baseline_risk]}; the AI says ${RISK_LABELS[rules.assessed_risk]}.`}
        </p>
        <ul className="muted small">
          {rules.baseline_reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      </section>

      <section className="panel" aria-labelledby="guidance-title">
        <h2 id="guidance-title">Public guidance used</h2>
        <p className="muted small">
          Retrieved by search over a curated set of public CMS and HHS-OIG passages. It explains how
          to check a signal; it never proves a fact about this case and is not binding policy for a
          private long-term care insurer.
        </p>
        {guidance.status === 'available' ? (
          <>
            {guidance.mode === 'keyword_only' && (
              <p className="muted small">
                Keyword search only ({reasonText(guidance.reason_code ?? 'unknown')}).
              </p>
            )}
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
          </>
        ) : (
          <p className="muted small">
            No public guidance was retrieved ({reasonText(guidance.reason_code ?? guidance.status)}).
          </p>
        )}
        <p className="muted small meta-line">
          {record.model ? `Drafted by ${record.model}` : 'Rules-only fallback'},{' '}
          {formatUtc(record.generated_at)}. Prompt {record.versions.prompt_version}, playbook{' '}
          {record.versions.playbook_version}.
        </p>
      </section>
    </>
  )
}

function CaseForAgainst({
  draft,
  labels,
  onOpen,
}: {
  draft: Draft
  labels: Map<string, string>
  onOpen: OpenCitation
}) {
  return (
    <div className="for-against">
      <section aria-labelledby="case-for-title">
        <h3 id="case-for-title">Case for a concern</h3>
        <p>{draft.case_for.text}</p>
        <Cites ids={draft.case_for.evidence_ids} labels={labels} onOpen={onOpen} />
      </section>
      <section aria-labelledby="case-against-title">
        <h3 id="case-against-title">Case against</h3>
        <p>{draft.case_against.text}</p>
        <Cites ids={draft.case_against.evidence_ids} labels={labels} onOpen={onOpen} />
      </section>
    </div>
  )
}

/** Findings tab: competing explanations and the findings the investigator accepts or rejects. */
export function FindingsTab({
  client,
  record,
  review,
  onOpenCitation,
  onReviewChanged,
  onRefresh,
}: {
  client: ApiClient
  record: AssessmentRecord
  review: CaseReview
  onOpenCitation: OpenCitation
  onReviewChanged: () => void
  onRefresh: () => void
}) {
  const labels = citationLabels(record)
  const { draft } = record
  const caseId = record.summary.ref.case_id
  const assessmentId = record.summary.ref.assessment_id
  // The review lists verdicts on the current version only, since finding IDs restart per version.
  const decisions = new Map(review.finding_decisions.map((item) => [item.finding_id, item]))
  const pending = record.findings.filter((f) => !decisions.has(f.finding_id)).length

  return (
    <>
      <section className="panel" aria-labelledby="findings-title">
        <div className="panel-header">
          <h2 id="findings-title">Findings to review</h2>
          <span className="muted small">
            {pending} of {record.findings.length} pending
          </span>
        </div>
        {record.findings.length === 0 ? (
          <p className="muted">This assessment has no AI findings to accept or reject.</p>
        ) : (
          <>
            <p className="muted small">
              Accept or reject each interpretation; rejecting needs a short reason. Verdicts never
              change the case status or the supplied values.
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
                  labels={labels}
                  onOpen={onOpenCitation}
                  onChanged={onReviewChanged}
                  onRefresh={onRefresh}
                />
              ))}
            </ul>
          </>
        )}
      </section>

      <section className="panel" aria-labelledby="explanations-title">
        <h2 id="explanations-title">Competing explanations</h2>
        {draft ? (
          <>
            <CaseForAgainst draft={draft} labels={labels} onOpen={onOpenCitation} />
            <h3>Ranked, best fit first</h3>
            <ol className="hypotheses">
              {draft.hypotheses.map((hypothesis, index) => (
                <li key={index}>
                  <span className={`badge hypothesis-${hypothesis.kind}`}>
                    {hypothesis.kind === 'legitimate' ? 'Legitimate' : 'Concerning'}
                  </span>{' '}
                  {hypothesis.explanation}
                  {hypothesis.evidence_for.length > 0 && (
                    <div className="small">
                      Supported by:{' '}
                      <Cites ids={hypothesis.evidence_for} labels={labels} onOpen={onOpenCitation} />
                    </div>
                  )}
                  {hypothesis.evidence_against.length > 0 && (
                    <div className="small">
                      Weighs against it:{' '}
                      <Cites
                        ids={hypothesis.evidence_against}
                        labels={labels}
                        onOpen={onOpenCitation}
                      />
                    </div>
                  )}
                  <div className="muted small">
                    The record that would decide it: {hypothesis.deciding_record}
                  </div>
                </li>
              ))}
            </ol>
          </>
        ) : (
          <p className="notice tone-warning">
            AI draft unavailable ({reasonText(record.summary.fallback_reason ?? 'unknown')}). This
            is the labeled rules-only fallback: there is no case for and against or ranked
            explanation.
          </p>
        )}
      </section>
    </>
  )
}
