import { useState, type ReactNode } from 'react'

import type { ApiClient } from '../../api/client'
import type { AssessmentRecord, CaseDetail, SourceAvailability } from '../../api/types'
import { PROVENANCE_LABELS } from '../runtime/runtimeLabels'
import { AssessmentPanel } from './AssessmentPanel'
import { CitationPanel } from './CitationPanel'
import { documentPageCitation } from './citations'
import { ErrorNotice } from './ErrorNotice'
import {
  aiDisagreesWithRules,
  callLabel,
  HOLD_LABELS,
  LANE_LABELS,
  reasonText,
  RISK_LABELS,
  STATUS_LABELS,
  SUGGESTED_STATUS,
} from './labels'
import { RecordsRequestEditor } from './RecordsRequestEditor'
import { ReviewPanel } from './ReviewPanel'
import { queueHref } from './routing'
import { useResource } from './useResource'

export interface ConversationSlotProps {
  caseId: string
  /** The assessment on screen; questions about it must explain this version. */
  assessmentId: string
  onOpenCitation: (citationId: string) => void
  /** Reloads the case, for example after a reassessment saves a newer version. */
  onAssessmentChanged: () => void
}

/** Where PR #7 mounts the Ask this case panel, without rewriting the case shell. */
export type ConversationSlot = (props: ConversationSlotProps) => ReactNode

const SOURCE_STATUS: Record<SourceAvailability['status'], string> = {
  available: 'Available',
  empty: 'Checked, no matching records',
  unavailable: 'Not available',
  error: 'Could not be read',
}

function sourceDetail(source: SourceAvailability): string {
  if (source.reason_code === 'not_connected') return 'Not connected'
  if (source.reason_code === 'not_supplied') return 'Not supplied by any connected source'
  return SOURCE_STATUS[source.status]
}

function CitationButton({
  id,
  label,
  onOpen,
}: {
  id: string
  label: string
  onOpen: (id: string) => void
}) {
  return (
    <button type="button" className="citation" onClick={() => onOpen(id)} title={id}>
      {label}
    </button>
  )
}

function DocumentsPanel({
  client,
  caseId,
  onOpen,
}: {
  client: ApiClient
  caseId: string
  onOpen: (id: string) => void
}) {
  const { resource, reload } = useResource((signal) => client.listDocuments(caseId, signal), caseId)
  return (
    <section className="panel" aria-labelledby="documents-title">
      <h2 id="documents-title">Supporting documents</h2>
      {resource.status === 'loading' && <p role="status">Loading documents…</p>}
      {resource.status === 'error' && (
        <ErrorNotice error={resource.error} title="Cannot list documents" onRetry={reload} />
      )}
      {resource.status === 'ready' &&
        (resource.data.status === 'available' && resource.data.data ? (
          <ul className="plain-list">
            {resource.data.data.map((document) => (
              <li key={document.document_id}>
                <strong>{document.title}</strong>{' '}
                <span className="muted">
                  ({document.category.replace('_', ' ')}, supplied by the investigator)
                </span>
                <div>
                  {Array.from({ length: document.page_count }, (_, index) => index + 1).map(
                    (page) => (
                      <CitationButton
                        key={page}
                        id={documentPageCitation(caseId, document.document_id, page)}
                        label={`Page ${page}`}
                        onOpen={onOpen}
                      />
                    ),
                  )}
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">
            {resource.data.reason_code === 'not_supplied'
              ? 'Not supplied by any connected source.'
              : 'No documents could be listed.'}
          </p>
        ))}
    </section>
  )
}

function CaseBody({
  client,
  detail,
  assessment,
  reloadCase,
  conversationSlot,
}: {
  client: ApiClient
  detail: CaseDetail
  assessment: AssessmentRecord
  reloadCase: () => void
  conversationSlot?: ConversationSlot
}) {
  const [citation, setCitation] = useState<string | null>(null)
  // Review writes reload only the review, so an open citation and the page stay in place.
  const { resource: reviewResource, reload: reloadReview } = useResource(
    (signal) => client.getReview(detail.case_id, signal),
    detail.case_id,
    { keepPrevious: true },
  )
  const summary = detail.current_assessment
  const assessmentId = summary.ref.assessment_id
  const provenance = PROVENANCE_LABELS[detail.batch.provenance]
  const review = reviewResource.status === 'ready' ? reviewResource.data : null
  const disagree = aiDisagreesWithRules({
    assessment: summary,
    rule_baseline_risk: detail.rule_baseline_risk,
    holds: detail.holds,
  })
  const action = assessment.draft?.recommended_action.action_type

  return (
    <div className="case-layout">
      <div className="case-main">
        <section className="panel case-hero" aria-labelledby="case-title">
          <p className="breadcrumb">
            <a href={queueHref({ lane: detail.lane })}>← {LANE_LABELS[detail.lane]}</a>
          </p>
          <h2 id="case-title">
            {detail.case_id} <span className="muted">· {detail.care_type}</span>
          </h2>
          <p className="muted">
            Claim {detail.claim_number} · Status{' '}
            {STATUS_LABELS[review?.review_status ?? detail.review_status]} · {provenance}
          </p>
          <div className={`call call-${summary.risk_level}`}>
            <p className="call-label">
              <strong>{callLabel(summary)}</strong>
              <span className={`risk-pill risk-${summary.risk_level}`}>
                Risk {RISK_LABELS[summary.risk_level]}
              </span>
              {summary.confidence && (
                <span className="muted small">{summary.confidence} confidence</span>
              )}
            </p>
            <p className="takeaway">{summary.takeaway}</p>
            {summary.first_step && (
              <p>
                <strong>First step:</strong> {summary.first_step}
              </p>
            )}
            {summary.fallback_reason && (
              <p className="muted">AI draft unavailable ({reasonText(summary.fallback_reason)}).</p>
            )}
            {summary.citations.length > 0 && (
              <p>
                Based on:{' '}
                {summary.citations.map((ref) => (
                  <CitationButton
                    key={ref.citation_id}
                    id={ref.citation_id}
                    label={ref.label}
                    onOpen={setCitation}
                  />
                ))}
              </p>
            )}
            <p className="muted">
              Assessment <code>{assessmentId}</code> (version {summary.ref.version}).{' '}
              {disagree
                ? `AI vs. rules: the rule baseline says ${RISK_LABELS[detail.rule_baseline_risk]}.`
                : `The rule baseline agrees (${RISK_LABELS[detail.rule_baseline_risk]}).`}
            </p>
          </div>
          {detail.holds.length > 0 && (
            <div className="notice tone-warning" role="note">
              <strong>Safety holds</strong>
              <ul>
                {detail.holds.map((hold) => (
                  <li key={hold.code}>
                    {HOLD_LABELS[hold.code]}: {hold.message}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>

        {reviewResource.status === 'loading' && <p role="status">Loading the review…</p>}
        {reviewResource.status === 'error' && (
          <ErrorNotice
            error={reviewResource.error}
            title="Cannot load the review"
            onRetry={reloadReview}
          />
        )}
        {/* Reviewing a superseded version would only end in a stale-write refusal. */}
        {review && review.current_assessment_id !== assessmentId && (
          <div className="notice tone-warning" role="alert">
            <p>
              <strong>This case has a newer assessment.</strong> Refresh before reviewing, so your
              decisions apply to the version you read.
            </p>
            <button type="button" onClick={reloadCase}>
              Refresh the case
            </button>
          </div>
        )}
        {review && review.current_assessment_id === assessmentId && (
          <AssessmentPanel
            client={client}
            record={assessment}
            review={review}
            onOpenCitation={setCitation}
            onReviewChanged={reloadReview}
            onRefresh={reloadCase}
          />
        )}

        <section className="panel" aria-labelledby="evidence-title">
          <h2 id="evidence-title">Case evidence</h2>
          <table className="evidence-table">
            <tbody>
              {detail.evidence.map((item) => (
                <tr key={item.citation.citation_id}>
                  <th scope="row">{item.label}</th>
                  <td>
                    {item.value_status === 'missing'
                      ? 'Missing — needs checking'
                      : item.value_status === 'invalid'
                        ? `Invalid: ${String(item.value)}`
                        : typeof item.value === 'boolean'
                          ? item.value
                            ? 'Yes'
                            : 'No'
                          : String(item.value)}
                  </td>
                  <td>
                    <CitationButton
                      id={item.citation.citation_id}
                      label="Source"
                      onOpen={setCitation}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3>Other case sources</h3>
          <ul className="plain-list">
            {detail.sources.map((source) => (
              <li key={source.source_id}>
                {source.display_name}: <strong>{sourceDetail(source)}</strong>
              </li>
            ))}
          </ul>
        </section>

        <DocumentsPanel client={client} caseId={detail.case_id} onOpen={setCitation} />
        {review && review.current_assessment_id === assessmentId && (
          <>
            <ReviewPanel
              client={client}
              caseDetail={detail}
              review={review}
              suggested={action ? SUGGESTED_STATUS[action] : undefined}
              onChanged={reloadReview}
              onRefresh={reloadCase}
              onOpenCitation={setCitation}
            />
            <RecordsRequestEditor
              client={client}
              caseDetail={detail}
              // Until a version is saved, the template follows new verdicts and notes.
              reviewKey={`${review.finding_decisions.map((d) => d.finding_id + d.verdict).join()}|${review.notes.length}`}
              onRefresh={reloadCase}
            />
          </>
        )}
      </div>

      <div className="case-side">
        {citation && (
          <CitationPanel
            client={client}
            caseId={detail.case_id}
            notes={review?.notes ?? []}
            citationId={citation}
            onClose={() => setCitation(null)}
          />
        )}
        {conversationSlot ? (
          conversationSlot({
            caseId: detail.case_id,
            assessmentId,
            onOpenCitation: setCitation,
            onAssessmentChanged: reloadCase,
          })
        ) : (
          <section className="panel muted" aria-label="Ask this case">
            <h2>Ask this case</h2>
            <p>Questions about this case arrive with the case conversation feature.</p>
          </section>
        )}
      </div>
    </div>
  )
}

/** One case: the AI's call, evidence and citations, and the investigator's review. */
export function CaseView({
  client,
  caseId,
  conversationSlot,
}: {
  client: ApiClient
  caseId: string
  conversationSlot?: ConversationSlot
}) {
  const { resource, reload } = useResource(
    // The full assessment is read by the ID the case shows, so both describe one version.
    (signal) =>
      client
        .getCase(caseId, signal)
        .then((detail) =>
          client
            .getAssessment(caseId, detail.current_assessment.ref.assessment_id, signal)
            .then(({ assessment }) => ({ detail, assessment })),
        ),
    caseId,
  )

  if (resource.status === 'loading') return <p role="status">Loading {caseId}…</p>
  if (resource.status === 'error') {
    return <ErrorNotice error={resource.error} title={`Cannot open ${caseId}`} onRetry={reload} />
  }
  return (
    <CaseBody
      // A reload (for example after a stale save) remounts the body with fresh review state.
      key={resource.data.detail.current_assessment.ref.assessment_id}
      client={client}
      detail={resource.data.detail}
      assessment={resource.data.assessment}
      reloadCase={reload}
      conversationSlot={conversationSlot}
    />
  )
}
