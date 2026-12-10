import { useState } from 'react'

import type { ApiClient } from '../../api/client'
import type { ApiRequestError } from '../../api/errors'
import type { AssessmentRecord, CaseReview, LabeledFinding } from '../../api/types'
import { formatUtc } from '../runtime/runtimeLabels'
import { citationLabels } from './citations'
import {
  ACTION_LABELS,
  reasonText,
  RISK_LABELS,
  SOURCE_LABELS,
  WEIGHT_LABELS,
} from './labels'
import { toApiRequestError } from './useResource'
import { WriteError } from './WriteError'

type Draft = NonNullable<AssessmentRecord['draft']>
type OpenCitation = (citationId: string) => void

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

  return (
    <li className="finding">
      <p>
        {finding.text} <span className="badge">{SOURCE_LABELS[finding.label]}</span>
      </p>
      <Cites ids={finding.evidence.map((ref) => ref.citation_id)} labels={labels} onOpen={onOpen} />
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

/** The saved assessment in full: why the AI made its call, and the findings to accept or reject. */
export function AssessmentPanel({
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
  const { draft, rule_comparison: rules, guidance } = record
  const caseId = record.summary.ref.case_id
  const assessmentId = record.summary.ref.assessment_id
  // The review lists verdicts on the current version only, since finding IDs restart per version.
  const decisions = new Map(review.finding_decisions.map((item) => [item.finding_id, item]))

  return (
    <section className="panel" aria-labelledby="assessment-title">
      <h2 id="assessment-title">Why this call</h2>
      {draft ? (
        <>
          <CaseForAgainst draft={draft} labels={labels} onOpen={onOpenCitation} />
          <p>
            <strong>Confidence:</strong> {draft.confidence_reason}
          </p>

          <h3>Signal weighting</h3>
          <table className="evidence-table">
            <tbody>
              {draft.signal_weighting.map((item) => (
                <tr key={item.signal}>
                  <th scope="row">{item.signal.replaceAll('_', ' ')}</th>
                  <td>
                    <span className={`badge weight-${item.weight}`}>{WEIGHT_LABELS[item.weight]}</span>
                  </td>
                  <td>
                    {item.reason}{' '}
                    <Cites ids={item.evidence_ids} labels={labels} onOpen={onOpenCitation} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          <h3>Possible explanations, best fit first</h3>
          <ol className="hypotheses">
            {draft.hypotheses.map((hypothesis, index) => (
              <li key={index}>
                <span className="badge">
                  {hypothesis.kind === 'legitimate' ? 'Legitimate' : 'Concerning'}
                </span>{' '}
                {hypothesis.explanation}
                {hypothesis.evidence_for.length > 0 && (
                  <div>
                    Supported by:{' '}
                    <Cites ids={hypothesis.evidence_for} labels={labels} onOpen={onOpenCitation} />
                  </div>
                )}
                {hypothesis.evidence_against.length > 0 && (
                  <div>
                    Weighs against it:{' '}
                    <Cites
                      ids={hypothesis.evidence_against}
                      labels={labels}
                      onOpen={onOpenCitation}
                    />
                  </div>
                )}
                <div className="muted">The record that would decide it: {hypothesis.deciding_record}</div>
              </li>
            ))}
          </ol>
        </>
      ) : (
        <p className="notice tone-warning">
          AI draft unavailable ({reasonText(record.summary.fallback_reason ?? 'unknown')}). This is
          the labeled rules-only fallback: there is no case for and against or ranked explanation.
        </p>
      )}

      <h3>Findings to review</h3>
      {record.findings.length === 0 ? (
        <p className="muted">This assessment has no AI findings to accept or reject.</p>
      ) : (
        <>
          <p className="muted">
            Accept or reject each interpretation. The supplied values stay as they are; rejecting
            needs a short reason. Your verdicts never change the case status.
          </p>
          <ul className="plain-list">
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

      <h3>
        Recommended checks
        {draft && (
          <span className="muted"> · {ACTION_LABELS[draft.recommended_action.action_type]}</span>
        )}
      </h3>
      <ol>
        {record.steps.map((step, index) => (
          <li key={index}>
            {step.text}{' '}
            {step.required_by_hold && <span className="badge tone-warning">Required by a safety hold</span>}{' '}
            <span className="badge">{SOURCE_LABELS[step.label]}</span>{' '}
            <Cites
              ids={step.evidence.map((ref) => ref.citation_id)}
              labels={labels}
              onOpen={onOpenCitation}
            />
          </li>
        ))}
      </ol>
      {draft && (
        <div className="notice" role="note">
          <strong>What would change this call:</strong> {draft.what_would_change_my_mind}
          <div className="muted">A possible result, not something observed.</div>
        </div>
      )}

      <h3>AI vs. rules</h3>
      <p>
        {rules.agrees
          ? `The rule baseline agrees: ${RISK_LABELS[rules.baseline_risk]}.`
          : `The rule baseline says ${RISK_LABELS[rules.baseline_risk]}; the AI says ${RISK_LABELS[rules.assessed_risk]}. Look at why before deciding.`}
      </p>
      <ul className="muted">
        {rules.baseline_reasons.map((reason) => (
          <li key={reason}>{reason}</li>
        ))}
      </ul>

      <h3>Public guidance used</h3>
      {guidance.status === 'available' ? (
        <>
          {guidance.mode === 'keyword_only' && (
            <p className="muted">
              Keyword search only ({reasonText(guidance.reason_code ?? 'unknown')}).
            </p>
          )}
          <ul className="plain-list">
            {guidance.passages.map((passage) => (
              <li key={passage.passage_id}>
                <button
                  type="button"
                  className="citation"
                  onClick={() => onOpenCitation(passage.citation_id)}
                >
                  {labels.get(passage.citation_id)}
                </button>
              </li>
            ))}
          </ul>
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
            <p className="muted">Not used: {draft.guidance_not_used_reason}</p>
          )}
        </>
      ) : (
        <p className="muted">
          No public guidance was retrieved ({reasonText(guidance.reason_code ?? guidance.status)}).
          Guidance explains how to check a signal; it never proves a fact about this case.
        </p>
      )}
      <p className="muted">
        {record.model ? `Drafted by ${record.model}` : 'Rules-only fallback'},{' '}
        {formatUtc(record.generated_at)}. Prompt {record.versions.prompt_version}, playbook{' '}
        {record.versions.playbook_version}.
      </p>
    </section>
  )
}
