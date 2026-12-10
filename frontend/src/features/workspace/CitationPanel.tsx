import type { ApiClient } from '../../api/client'
import type { CaseNote, CitationResolution, EvidenceItem } from '../../api/types'
import { parseCitation } from './citations'
import { ErrorNotice } from './ErrorNotice'
import { useResource } from './useResource'

function EvidenceValue({ item }: { item: EvidenceItem }) {
  if (item.value_status === 'missing') return <strong>Missing — needs checking</strong>
  if (item.value_status === 'invalid') return <strong>Invalid value: {String(item.value)}</strong>
  if (typeof item.value === 'boolean') return <strong>{item.value ? 'Yes' : 'No'}</strong>
  return <strong>{String(item.value)}</strong>
}

function Resolved({ resolution }: { resolution: CitationResolution }) {
  const { evidence, document_page: page, passage } = resolution
  if (evidence) {
    return (
      <>
        <p className="weight weight-evidence">Case evidence, as supplied by the referral file.</p>
        <h4>{evidence.label}</h4>
        <p>
          <EvidenceValue item={evidence} />
        </p>
      </>
    )
  }
  if (page) {
    return (
      <>
        <p className="weight weight-document">
          Uploaded by the investigator; not verified with the source system.
        </p>
        <h4>{page.citation.label}</h4>
        {page.text_status === 'extracted' && page.text ? (
          <pre className="page-text">{page.text}</pre>
        ) : (
          <p>Text not extracted from this page. Open the original file to read it.</p>
        )}
        {page.truncated && <p className="muted">The page text was shortened for display.</p>}
      </>
    )
  }
  if (passage) {
    return (
      <>
        <p className="weight weight-guidance">
          Public guidance. It explains how to check a signal and never proves a fact about this
          case.
        </p>
        <h4>{passage.heading ?? passage.locator}</h4>
        <blockquote className="page-text">{passage.text}</blockquote>
        <p className="muted">
          {passage.source.publisher},{' '}
          <a href={passage.source.url} target="_blank" rel="noreferrer">
            {passage.source.title}
          </a>
          , {passage.locator}. Retrieved {passage.source.retrieved_on}.
        </p>
      </>
    )
  }
  return <p>This reference has nothing to show.</p>
}

function ServerCitation({
  client,
  caseId,
  citationId,
}: {
  client: ApiClient
  caseId: string
  citationId: string
}) {
  const { resource, reload } = useResource(
    (signal) => client.resolveCitation(caseId, citationId, signal),
    `${caseId}/${citationId}`,
  )
  if (resource.status === 'loading') return <p role="status">Opening the source…</p>
  if (resource.status === 'error') {
    return <ErrorNotice error={resource.error} title="Cannot open this source" onRetry={reload} />
  }
  return <Resolved resolution={resource.data} />
}

/** Opens a citation next to the case without leaving it, and says how much weight it carries. */
export function CitationPanel({
  client,
  caseId,
  notes,
  citationId,
  onClose,
}: {
  client: ApiClient
  caseId: string
  notes: CaseNote[]
  citationId: string
  onClose: () => void
}) {
  const parsed = parseCitation(citationId)
  let body
  if (!parsed) {
    body = <p>This reference is not in a format the workspace can open.</p>
  } else if (parsed.kind === 'N') {
    const note = notes.find((entry) => entry.citation_id === citationId)
    body = (
      <>
        <p className="weight weight-note">Investigator's report, not verified evidence.</p>
        <p>{note ? note.text : 'This note is not on this case.'}</p>
      </>
    )
  } else if (parsed.kind === 'P') {
    // P: a conclusion from another case, shown only as a hint of what to check.
    body = (
      <p className="weight weight-guidance">
        A conclusion saved on case {parsed.caseId}. It suggests what to check first; it is not
        evidence about this case.
      </p>
    )
  } else {
    // E, D and K resolve on the server, which refuses another case's sources.
    body = <ServerCitation key={citationId} client={client} caseId={caseId} citationId={citationId} />
  }

  return (
    <aside className="panel citation-panel" aria-labelledby="citation-title">
      <div className="panel-header">
        <h3 id="citation-title">
          Source <code>{citationId}</code>
        </h3>
        <button type="button" onClick={onClose}>
          Close
        </button>
      </div>
      {body}
    </aside>
  )
}
