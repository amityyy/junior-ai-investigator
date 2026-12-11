import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'

import type { ApiClient } from '../../api/client'
import type { ApiRequestError } from '../../api/errors'
import type {
  AssessmentRecord,
  AssessmentSummary,
  CaseDetail,
  CaseReview,
  DocumentCategory,
  QueueItem,
  QueueResponse,
  SourceAvailability,
} from '../../api/types'
import { PROVENANCE_LABELS } from '../runtime/runtimeLabels'
import { OverviewTab, ReasoningTab } from './AssessmentPanel'
import { CitationPanel } from './CitationPanel'
import { documentPageCitation } from './citations'
import { ErrorNotice } from './ErrorNotice'
import {
  CALL_MEANING,
  callLabel,
  claimAmountCents,
  CONFIDENCE_MEANING,
  formatCents,
  HOLD_LABELS,
  LANE_LABELS,
  LANE_ORDER,
  reasonText,
  RISK_LABELS,
  STATUS_LABELS,
  strongestThread,
  SUGGESTED_STATUS,
} from './labels'
import { RecordsRequestEditor } from './RecordsRequestEditor'
import { ReviewPanel } from './ReviewPanel'
import { CASE_TABS, caseHref, laneHref, type CaseTab } from './routing'
import { toApiRequestError, useResource } from './useResource'
import { caseStarters } from './starters'
import { WriteError } from './WriteError'

export interface ConversationSlotProps {
  caseId: string
  /** The assessment on screen; questions about it must explain this version. */
  assessmentId: string
  onOpenCitation: (citationId: string) => void
  /** Reloads the case, for example after a reassessment saves a newer version. */
  onAssessmentChanged: () => void
  /** Suggested questions built from this case's assessment. */
  starters?: string[]
}

/** Where PR #7 mounts the Ask this case panel, without rewriting the case shell. */
export type ConversationSlot = (props: ConversationSlotProps) => ReactNode

const TAB_LABELS: Record<CaseTab, string> = {
  overview: 'Overview',
  reasoning: 'Reasoning',
  documents: 'Documents',
  decision: 'Decision & records',
}

const CATEGORIES: DocumentCategory[] = [
  'invoice',
  'service_log',
  'care_plan',
  'rate_agreement',
  'payment_record',
  'correspondence',
  'other',
]

// The record each unconnected source would supply, for the "expected records" list.
const EXPECTED_RECORDS: Record<string, string> = {
  payments: 'Payment and reversal history for the billed lines',
  policy: 'Policy terms, benefit limits and the approved plan of care',
  investigation_history: 'Prior investigations of this member and provider',
}

function sourceDetail(source: SourceAvailability): string {
  if (source.reason_code === 'not_connected') return 'Not connected'
  if (source.reason_code === 'not_supplied') return 'Not supplied by any connected source'
  if (source.status === 'available') return 'Available'
  if (source.status === 'empty') return 'Checked, no matching records'
  return 'Could not be read'
}

function sourceTone(source: SourceAvailability): string {
  if (source.status === 'available') return 'available'
  return source.reason_code === 'not_connected' ? 'not-connected' : 'not-supplied'
}

/** Keeps "no access", "nothing provided yet" and "checked and empty" apart, so an unknown is
 *  never read as clean. */
function sourceMeaning(source: SourceAvailability): string {
  if (source.reason_code === 'not_connected') return 'This app has no access: unknown, not clean.'
  if (source.reason_code === 'not_supplied') return 'Nothing provided yet: unknown, not clean.'
  if (source.status === 'available') return 'Read for this assessment.'
  if (source.status === 'empty') return 'Checked: no matching records were found.'
  return 'Could not be read: treat as unknown.'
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

/** The queue beside the case, so the next referral is one click away. */
function QueueSidebar({
  items,
  caseId,
  open,
  onToggle,
}: {
  items: QueueItem[]
  caseId: string
  open: boolean
  onToggle: () => void
}) {
  const [search, setSearch] = useState('')
  const term = search.trim().toLowerCase()
  const shown = items.filter(
    (item) =>
      !term ||
      item.case_id.toLowerCase().includes(term) ||
      item.care_type.toLowerCase().includes(term),
  )
  return (
    <aside className={`queue-sidebar ${open ? 'open' : 'closed'}`} aria-label="Case queue">
      <div className="queue-sidebar-head">
        <strong>Case queue</strong>
        <button type="button" className="icon-button" onClick={onToggle} aria-expanded={open}>
          {open ? '«' : '»'}
          <span className="visually-hidden">{open ? 'Hide the queue' : 'Show the queue'}</span>
        </button>
      </div>
      {open && (
        <>
          <input
            className="queue-search"
            type="search"
            placeholder="Search case or care type"
            aria-label="Search the queue"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          {LANE_ORDER.map((lane) => {
            const rows = shown.filter((item) => item.lane === lane)
            if (rows.length === 0) return null
            return (
              <div key={lane} className={`queue-group lane-${lane}`}>
                <p className="queue-group-title">
                  {LANE_LABELS[lane]} <span>{rows.length}</span>
                </p>
                <ul>
                  {rows.map((item) => (
                    <li key={item.case_id}>
                      <a
                        href={caseHref(item.case_id)}
                        aria-current={item.case_id === caseId ? 'page' : undefined}
                      >
                        <span className={`risk-dot risk-${item.assessment.risk_level}`} />
                        <span className="queue-item-id">{item.case_id}</span>
                        <span className="queue-item-type">{item.care_type}</span>
                        {item.review_status !== 'not_started' && (
                          <span className="queue-item-done" title={STATUS_LABELS[item.review_status]}>
                            ✓
                          </span>
                        )}
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            )
          })}
        </>
      )}
    </aside>
  )
}

function UploadForm({
  client,
  caseId,
  onUploaded,
}: {
  client: ApiClient
  caseId: string
  onUploaded: () => void
}) {
  const [file, setFile] = useState<File | null>(null)
  const [category, setCategory] = useState<DocumentCategory>('invoice')
  const [title, setTitle] = useState('')
  const [saving, setSaving] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const [error, setError] = useState<ApiRequestError | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!file) return
    setSaving(true)
    setError(null)
    try {
      const result = await client.uploadDocument(caseId, {
        file,
        fileName: file.name,
        category,
        title: title.trim() || undefined,
      })
      const warnings = result.document.warnings.map((w) => w.message).join(' ')
      setNote(
        `${result.duplicate ? 'Already on this case.' : `Saved as ${result.document.document_id}.`} ${warnings}`.trim(),
      )
      setFile(null)
      setTitle('')
      onUploaded()
    } catch (caught) {
      setError(toApiRequestError(caught))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form className="upload-form" onSubmit={submit} aria-label="Upload a document">
      <label className="field">
        File (PDF, image or text, up to 10 MB)
        <input
          type="file"
          accept=".pdf,.png,.jpg,.jpeg,.txt,.csv"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
      </label>
      <div className="upload-row">
        <label className="field">
          Type
          <select
            value={category}
            onChange={(event) => setCategory(event.target.value as DocumentCategory)}
          >
            {CATEGORIES.map((value) => (
              <option key={value} value={value}>
                {reasonText(value)}
              </option>
            ))}
          </select>
        </label>
        <label className="field grow">
          Title (optional)
          <input value={title} onChange={(event) => setTitle(event.target.value)} />
        </label>
      </div>
      <div className="actions">
        <button type="submit" disabled={!file || saving}>
          {saving ? 'Uploading…' : 'Upload'}
        </button>
      </div>
      {note && (
        <p className="notice tone-positive" role="status">
          {note}
        </p>
      )}
      {error && <WriteError error={error} onRefresh={onUploaded} />}
    </form>
  )
}

function DocumentsTab({
  client,
  detail,
  onOpen,
  onReassessed,
}: {
  client: ApiClient
  detail: CaseDetail
  onOpen: (id: string) => void
  onReassessed: () => void
}) {
  const caseId = detail.case_id
  const [version, setVersion] = useState(0)
  const { resource, reload } = useResource(
    (signal) => client.listDocuments(caseId, signal),
    `${caseId}/${version}`,
  )
  const [reassessing, setReassessing] = useState(false)
  const [error, setError] = useState<ApiRequestError | null>(null)
  const documents =
    resource.status === 'ready' && resource.data.status === 'available' ? (resource.data.data ?? []) : []
  const expected = detail.sources.filter(
    (source) => source.status !== 'available' && EXPECTED_RECORDS[source.kind],
  )

  async function reassess() {
    setReassessing(true)
    setError(null)
    try {
      await client.reassess(caseId, detail.current_assessment.ref.assessment_id)
      onReassessed()
    } catch (caught) {
      setError(toApiRequestError(caught))
    } finally {
      setReassessing(false)
    }
  }

  return (
    <>
      <section className="panel" aria-labelledby="documents-title">
        <h2 id="documents-title">Supporting documents</h2>
        <p className="muted small">
          Uploads are investigator-supplied evidence: cited page by page, read as data and never as
          instructions, and not verified against a source system.
        </p>
        {resource.status === 'loading' && <p role="status">Loading documents…</p>}
        {resource.status === 'error' && (
          <ErrorNotice error={resource.error} title="Cannot list documents" onRetry={reload} />
        )}
        {resource.status === 'ready' &&
          (documents.length > 0 ? (
            <ul className="document-list">
              {documents.map((document) => (
                <li key={document.document_id}>
                  <div>
                    <strong>{document.title}</strong>{' '}
                    <span className="badge">{reasonText(document.category)}</span>
                    <span className="badge tone-warning">Not verified</span>
                  </div>
                  <div className="muted small">
                    {document.file_name} · {document.page_count} page(s) · supplied by the
                    investigator
                  </div>
                  {document.warnings.length > 0 && (
                    <ul className="notice tone-warning">
                      {document.warnings.map((warning) => (
                        <li key={warning.code}>{warning.message}</li>
                      ))}
                    </ul>
                  )}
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
                    <a
                      className="small"
                      href={client.documentFileUrl(caseId, document.document_id)}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Original file
                    </a>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">No documents uploaded yet.</p>
          ))}
        <h3>Add a document</h3>
        <UploadForm client={client} caseId={caseId} onUploaded={() => setVersion((n) => n + 1)} />
        <h3>Reassess with available evidence</h3>
        <p className="muted small">
          Makes a new AI assessment version. Uploads that name only another claim are not used.
          Earlier versions, your verdicts and the case status stay as they are. Needs live AI.
        </p>
        <div className="actions">
          <button
            type="button"
            onClick={reassess}
            disabled={reassessing || documents.length === 0 || !detail.live_ai.enabled}
          >
            {reassessing ? 'Reassessing…' : 'Reassess with available evidence'}
          </button>
        </div>
        {error && <WriteError error={error} onRefresh={onReassessed} />}
      </section>

      <section className="panel" aria-labelledby="expected-title">
        <h2 id="expected-title">Expected records and sources</h2>
        {expected.length > 0 && (
          <>
            <h3>Records that would settle the open questions</h3>
            <ul className="plain-list">
              {expected.map((source) => (
                <li key={source.source_id}>
                  {EXPECTED_RECORDS[source.kind]} <span className="muted small">— {source.display_name}: {sourceDetail(source)}</span>
                </li>
              ))}
            </ul>
          </>
        )}
        <h3>Source availability</h3>
        <table className="evidence-table source-table">
          <thead>
            <tr>
              <th scope="col">Source</th>
              <th scope="col">Status</th>
              <th scope="col">What it means</th>
            </tr>
          </thead>
          <tbody>
            {detail.sources.map((source) => (
              <tr key={source.source_id} className={`source-${sourceTone(source)}`}>
                <th scope="row">{source.display_name}</th>
                <td>
                  <strong>{sourceDetail(source)}</strong>
                </td>
                <td className="small">{sourceMeaning(source)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  )
}

function VersionList({ versions, current }: { versions: AssessmentSummary[]; current: string }) {
  return (
    <section className="panel" aria-labelledby="versions-title">
      <details className="inline-details">
        <summary>
          <h2 id="versions-title">Assessment versions ({versions.length})</h2>
        </summary>
        <ol className="version-list" reversed>
          {[...versions].reverse().map((version) => (
            <li key={version.ref.assessment_id}>
              <div>
                <strong>v{version.ref.version}</strong> · {callLabel(version)}{' '}
                <span className={`risk-pill risk-${version.risk_level}`}>
                  {RISK_LABELS[version.risk_level]}
                </span>
                {version.ref.assessment_id === current && <span className="badge">On screen</span>}
              </div>
              <div className="small">{version.takeaway}</div>
            </li>
          ))}
        </ol>
        <p className="muted small">Versions are never overwritten; each decision records the version it was based on.</p>
      </details>
    </section>
  )
}

function CaseBody({
  client,
  detail,
  assessment,
  queue,
  tab,
  reloadCase,
  onQueueChanged,
  conversationSlot,
}: {
  client: ApiClient
  detail: CaseDetail
  assessment: AssessmentRecord
  queue: QueueResponse | null
  tab: CaseTab
  reloadCase: () => void
  /** Reloads the sidebar queue after a write that changes a case's status or lane. */
  onQueueChanged: () => void
  conversationSlot?: ConversationSlot
}) {
  const [citation, setCitation] = useState<string | null>(null)
  const pendingSection = useRef<string | null>(null)
  // Review writes reload only the review, so an open citation and the page stay in place.
  const { resource: reviewResource, reload: reloadReview } = useResource(
    (signal) => client.getReview(detail.case_id, signal),
    detail.case_id,
    { keepPrevious: true },
  )
  const { resource: historyResource } = useResource(
    (signal) => client.getAssessmentHistory(detail.case_id, signal),
    `${detail.case_id}/${detail.current_assessment.ref.assessment_id}`,
  )
  const summary = detail.current_assessment
  const assessmentId = summary.ref.assessment_id
  const review = reviewResource.status === 'ready' ? reviewResource.data : null
  const current = review !== null && review.current_assessment_id === assessmentId
  const status = review?.review_status ?? detail.review_status
  const versions = historyResource.status === 'ready' ? historyResource.data.versions : [summary]
  const strongest = strongestThread(assessment)
  const action = assessment.draft?.recommended_action.action_type
  const holds = detail.holds
  const amountCents = claimAmountCents(
    detail.evidence.find((item) => item.citation.citation_id.endsWith(':claim_amount_usd')),
  )
  const supplied = (field: string) => {
    const item = detail.evidence.find((e) => e.citation.citation_id.endsWith(`:${field}`))
    return item?.value_status === 'present' ? String(item.value) : null
  }
  const pendingFindings =
    review && current ? assessment.findings.length - review.finding_decisions.length : null
  const items = queue?.items ?? []
  const index = items.findIndex((item) => item.case_id === detail.case_id)
  const next = index >= 0 ? items[(index + 1) % items.length] : undefined
  // A saved decision or note can change the case's status in the sidebar queue.
  const reviewChanged = () => {
    reloadReview()
    onQueueChanged()
  }

  // Action-bar buttons open the Decision tab and bring the chosen form into view.
  const scrollTo = (id: string) => {
    const target = document.getElementById(id)
    // A folded section opens when its action button is used.
    target?.querySelectorAll('details').forEach((d) => (d.open = true))
    target?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  }
  useEffect(() => {
    if (!pendingSection.current || tab !== 'decision' || !review) return
    scrollTo(pendingSection.current)
    pendingSection.current = null
  }, [tab, review])

  function openSection(id: string) {
    if (tab === 'decision') return scrollTo(id)
    pendingSection.current = id
    window.location.hash = caseHref(detail.case_id, 'decision')
  }

  return (
    <>
      <section className="panel case-hero" aria-labelledby="case-title">
        <div className="case-hero-top">
          <div>
            <p className="breadcrumb">
              <a href={laneHref(detail.lane)}>← {LANE_LABELS[detail.lane]}</a>
            </p>
            <h2 id="case-title">
              {detail.case_id} <span className="muted">· {detail.care_type}</span>
            </h2>
            <p className="case-facts">
              <span>Claim {detail.claim_number}</span>
              {amountCents !== null && <span>{formatCents(amountCents)}</span>}
              {supplied('claim_date') && <span>{supplied('claim_date')}</span>}
              {supplied('state') && <span>{supplied('state')}</span>}
              <span className={`lane-pill lane-${detail.lane}`}>{LANE_LABELS[detail.lane]}</span>
              <span>
                Assessment v{summary.ref.version} · {PROVENANCE_LABELS[detail.batch.provenance]}
              </span>
            </p>
          </div>
          <span className={`badge status-${status} status-large`}>{STATUS_LABELS[status]}</span>
        </div>
        <div className={`call-strip call-${summary.risk_level}`}>
          <strong title={summary.triage_call ? CALL_MEANING[summary.triage_call] : undefined}>
            {callLabel(summary)}
          </strong>
          <span className={`risk-pill risk-${summary.risk_level}`}>
            Risk {RISK_LABELS[summary.risk_level]}
          </span>
          {summary.confidence && (
            <span
              className="muted small"
              title={`Confidence in this triage call, not a probability of fraud: ${CONFIDENCE_MEANING[summary.confidence]}.`}
            >
              {summary.confidence} triage confidence
            </span>
          )}
          {strongest && (
            <span className={`crosscheck thread-${strongest.strength}`}>
              Strongest concern: {strongest.title} ({strongest.strength})
            </span>
          )}
        </div>
        {/* A held case's first step is the hold itself, which the holds box below already says. */}
        {summary.first_step && !holds.some((hold) => hold.message === summary.first_step) && (
          <p className="first-step-line">
            <strong>Next action:</strong> {summary.first_step}
          </p>
        )}
        {summary.fallback_reason && (
          <p className="muted small">AI draft unavailable ({reasonText(summary.fallback_reason)}).</p>
        )}
        {holds.length > 0 && (
          <div className="notice tone-warning" role="note">
            <strong>Safety holds</strong>
            <ul>
              {holds.map((hold) => (
                <li key={hold.code}>
                  {HOLD_LABELS[hold.code]}: {hold.message}{' '}
                  {hold.related_case_ids.map((other) => (
                    <a key={other} className="case-chip" href={caseHref(other)}>
                      Open {other}
                    </a>
                  ))}
                </li>
              ))}
            </ul>
          </div>
        )}
        {/* Reviewing a superseded version would only end in a stale-write refusal. */}
        {review && !current && (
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
      </section>

      <nav className="case-tabs" aria-label="Case sections">
        {CASE_TABS.map((value) => (
          <a
            key={value}
            href={caseHref(detail.case_id, value)}
            aria-current={tab === value ? 'page' : undefined}
          >
            {TAB_LABELS[value]}
            {value === 'overview' && pendingFindings !== null && pendingFindings > 0 && (
              <span className="tab-count" title="Findings waiting for your verdict">
                {pendingFindings}
              </span>
            )}
            {value === 'decision' && status !== 'not_started' && (
              <span className="tab-dot" aria-label="decided" />
            )}
          </a>
        ))}
      </nav>

      <div className="tab-body">
        {reviewResource.status === 'loading' && <p role="status">Loading the review…</p>}
        {reviewResource.status === 'error' && (
          <ErrorNotice
            error={reviewResource.error}
            title="Cannot load the review"
            onRetry={reloadReview}
          />
        )}
        {tab === 'overview' && (
          <OverviewTab
            client={client}
            record={assessment}
            detail={detail}
            review={review}
            current={current}
            versions={versions}
            onOpenCitation={setCitation}
            onReviewChanged={reloadReview}
            onRefresh={reloadCase}
          />
        )}
        {tab === 'reasoning' && (
          <ReasoningTab record={assessment} detail={detail} onOpenCitation={setCitation} />
        )}
        {tab === 'documents' && (
          <DocumentsTab client={client} detail={detail} onOpen={setCitation} onReassessed={reloadCase} />
        )}
        {tab === 'decision' && review && current && (
          <>
            <ReviewPanel
              client={client}
              caseDetail={detail}
              review={review}
              suggested={action ? SUGGESTED_STATUS[action] : undefined}
              onChanged={reviewChanged}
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
            <VersionList versions={versions} current={assessmentId} />
          </>
        )}
      </div>

      <div className="action-bar" role="toolbar" aria-label="Case actions">
        <button type="button" onClick={() => openSection('records-request')}>
          Request records
        </button>
        <button type="button" onClick={() => openSection('case-note')}>
          Add note
        </button>
        <button type="button" className="primary-action" onClick={() => openSection('case-decision')}>
          Record decision
        </button>
        <span className="action-spacer" />
        {next && (
          <a className="button" href={caseHref(next.case_id)}>
            Next case: {next.case_id} →
          </a>
        )}
      </div>

      <CaseSide
        client={client}
        detail={detail}
        assessmentId={assessmentId}
        starters={caseStarters(assessment, detail.signals)}
        citation={citation}
        notes={review?.notes ?? []}
        onCloseCitation={() => setCitation(null)}
        onOpenCitation={setCitation}
        reloadCase={reloadCase}
        conversationSlot={conversationSlot}
      />
    </>
  )
}

function CaseSide({
  client,
  detail,
  assessmentId,
  starters,
  citation,
  notes,
  onCloseCitation,
  onOpenCitation,
  reloadCase,
  conversationSlot,
}: {
  client: ApiClient
  detail: CaseDetail
  assessmentId: string
  starters: string[]
  citation: string | null
  notes: CaseReview['notes']
  onCloseCitation: () => void
  onOpenCitation: (id: string) => void
  reloadCase: () => void
  conversationSlot?: ConversationSlot
}) {
  return (
    <div className="case-side">
      {citation && (
        <CitationPanel
          client={client}
          caseId={detail.case_id}
          notes={notes}
          citationId={citation}
          onClose={onCloseCitation}
        />
      )}
      {conversationSlot ? (
        conversationSlot({
          caseId: detail.case_id,
          assessmentId,
          onOpenCitation,
          onAssessmentChanged: reloadCase,
          starters,
        })
      ) : (
        <section className="panel muted" aria-label="Ask this case">
          <h2>Ask this case</h2>
          <p>Questions about this case arrive with the case conversation feature.</p>
        </section>
      )}
    </div>
  )
}

/** One case as an investigation workspace: queue, tabbed case, and the Copilot beside it. */
export function CaseView({
  client,
  caseId,
  tab = 'overview',
  conversationSlot,
}: {
  client: ApiClient
  caseId: string
  tab?: CaseTab
  conversationSlot?: ConversationSlot
}) {
  const [queueOpen, setQueueOpen] = useState(true)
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
  // Keyed by case, so the sidebar shows decisions saved on the previous case; writes on this
  // case reload it too, so a saved decision or a new lane shows without leaving the page.
  const { resource: queueResource, reload: reloadQueue } = useResource(
    (signal) => client.getQueue(signal),
    caseId,
    { keepPrevious: true },
  )
  const queue = queueResource.status === 'ready' ? queueResource.data : null
  const reloadAll = () => {
    reload()
    reloadQueue()
  }

  return (
    <div className={`case-workspace ${queueOpen ? '' : 'queue-collapsed'}`}>
      <QueueSidebar
        items={queue?.items ?? []}
        caseId={caseId}
        open={queueOpen}
        onToggle={() => setQueueOpen((value) => !value)}
      />
      {resource.status === 'loading' && (
        <p className="case-loading" role="status">
          Loading {caseId}…
        </p>
      )}
      {resource.status === 'error' && (
        <div className="case-loading">
          <ErrorNotice error={resource.error} title={`Cannot open ${caseId}`} onRetry={reload} />
        </div>
      )}
      {resource.status === 'ready' && (
        <div className="case-main">
          <CaseBody
            // A reload (for example after a stale save) remounts the body with fresh review state.
            key={resource.data.detail.current_assessment.ref.assessment_id}
            client={client}
            detail={resource.data.detail}
            assessment={resource.data.assessment}
            queue={queue}
            tab={tab}
            reloadCase={reloadAll}
            onQueueChanged={reloadQueue}
            conversationSlot={conversationSlot}
          />
        </div>
      )}
    </div>
  )
}
