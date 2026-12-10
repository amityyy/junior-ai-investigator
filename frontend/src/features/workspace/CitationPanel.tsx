import type { ApiClient } from '../../api/client'
import type { CaseDetail, CaseNote, EvidenceItem } from '../../api/types'
import { parseCitation } from './citations'
import { ErrorNotice } from './ErrorNotice'
import { useResource } from './useResource'

function EvidenceValue({ item }: { item: EvidenceItem }) {
  if (item.value_status === 'missing') return <strong>Missing — needs checking</strong>
  if (item.value_status === 'invalid') return <strong>Invalid value: {String(item.value)}</strong>
  if (typeof item.value === 'boolean') return <strong>{item.value ? 'Yes' : 'No'}</strong>
  return <strong>{String(item.value)}</strong>
}

function DocumentPageView({
  client,
  caseId,
  documentId,
  page,
}: {
  client: ApiClient
  caseId: string
  documentId: string
  page: number
}) {
  const { resource } = useResource(
    (signal) => client.getDocumentPage(caseId, documentId, page, signal),
    `${caseId}/${documentId}/${page}`,
  )
  if (resource.status === 'loading') return <p role="status">Opening the page…</p>
  if (resource.status === 'error') {
    return <ErrorNotice error={resource.error} title="Cannot open this page" />
  }
  const data = resource.data
  return (
    <>
      <p className="weight weight-document">
        Uploaded by the investigator; not verified with the source system.
      </p>
      <h4>{data.citation.label}</h4>
      {data.text_status === 'extracted' && data.text ? (
        <pre className="page-text">{data.text}</pre>
      ) : (
        <p>Text not extracted from this page. Open the original file to read it.</p>
      )}
      {data.truncated && <p className="muted">The page text was shortened for display.</p>}
    </>
  )
}

/** Opens a citation next to the case without leaving it, and says how much weight it carries. */
export function CitationPanel({
  client,
  caseDetail,
  notes,
  citationId,
  onClose,
}: {
  client: ApiClient
  caseDetail: CaseDetail
  notes: CaseNote[]
  citationId: string
  onClose: () => void
}) {
  const parsed = parseCitation(citationId)
  let body
  if (!parsed) {
    body = <p>This reference is not in a format the workspace can open.</p>
  } else if (parsed.kind === 'E') {
    const item = caseDetail.evidence.find((entry) => entry.citation.citation_id === citationId)
    body = item ? (
      <>
        <p className="weight weight-evidence">Case evidence, as supplied by the referral file.</p>
        <h4>{item.label}</h4>
        <p>
          <EvidenceValue item={item} />
        </p>
      </>
    ) : (
      <p>This field is not in the evidence shown for {caseDetail.case_id}.</p>
    )
  } else if (parsed.kind === 'D') {
    // A page from another case is never shown here, even if its ID is cited.
    body =
      parsed.caseId === caseDetail.case_id ? (
        <DocumentPageView
          client={client}
          caseId={parsed.caseId}
          documentId={parsed.documentId}
          page={parsed.page}
        />
      ) : (
        <p>This document belongs to another case and cannot be opened here.</p>
      )
  } else if (parsed.kind === 'N') {
    const note = notes.find((entry) => entry.citation_id === citationId)
    body = (
      <>
        <p className="weight weight-note">Investigator's report, not verified evidence.</p>
        <p>{note ? note.text : 'This note is not on this case.'}</p>
      </>
    )
  } else if (parsed.kind === 'K') {
    body = (
      <>
        <p className="weight weight-guidance">
          Public guidance. It explains how to check a signal and never proves a fact about this
          case.
        </p>
        <p>
          Passage <code>{parsed.passageId}</code>. Opening the passage text needs the citation
          service, which arrives with the AI assessments.
        </p>
      </>
    )
  } else {
    // P: a conclusion from another case, shown only as a hint of what to check.
    body = (
      <p className="weight weight-guidance">
        A conclusion saved on case {parsed.caseId}. It suggests what to check first; it is not
        evidence about this case.
      </p>
    )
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
