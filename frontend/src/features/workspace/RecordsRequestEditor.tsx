import { useState, type ReactNode } from 'react'

import type { ApiClient } from '../../api/client'
import type { ApiRequestError } from '../../api/errors'
import type { CaseDetail, RecordsRequestDraft } from '../../api/types'
import { formatUtc } from '../runtime/runtimeLabels'
import { ErrorNotice } from './ErrorNotice'
import { toApiRequestError, useResource } from './useResource'
import { WriteError } from './WriteError'

// Inline `code` and **bold**, the only inline marks the template uses.
function inline(text: string): ReactNode[] {
  return text.split(/(`[^`]+`|\*\*[^*]+\*\*)/).map((part, index) => {
    if (part.startsWith('`') && part.endsWith('`')) return <code key={index}>{part.slice(1, -1)}</code>
    if (part.startsWith('**') && part.endsWith('**')) return <strong key={index}>{part.slice(2, -2)}</strong>
    return part
  })
}

/** A readable preview of the request: headings, checklists and bullets. Never runs HTML. */
function Preview({ markdown }: { markdown: string }) {
  const blocks: ReactNode[] = []
  let list: ReactNode[] = []
  const flush = () => {
    if (list.length) blocks.push(<ul key={`list-${blocks.length}`}>{list}</ul>)
    list = []
  }
  markdown.split('\n').forEach((line, index) => {
    const check = /^- \[( |x)\] (.*)$/.exec(line)
    if (check) {
      list.push(
        <li key={index} className="check-item">
          <span aria-hidden="true">{check[1] === 'x' ? '☑' : '☐'}</span> {inline(check[2] ?? '')}
        </li>,
      )
      return
    }
    if (line.startsWith('- ')) {
      list.push(<li key={index}>{inline(line.slice(2))}</li>)
      return
    }
    flush()
    if (line.startsWith('## ')) blocks.push(<h4 key={index}>{inline(line.slice(3))}</h4>)
    else if (line.startsWith('# ')) blocks.push(<h3 key={index}>{inline(line.slice(2))}</h3>)
    else if (line.trim()) blocks.push(<p key={index}>{inline(line)}</p>)
  })
  flush()
  return <div className="request-preview">{blocks}</div>
}

function Editor({
  client,
  caseDetail,
  draft,
  onSaved,
  onRefresh,
}: {
  client: ApiClient
  caseDetail: CaseDetail
  draft: RecordsRequestDraft
  onSaved: () => void
  onRefresh: () => void
}) {
  const [text, setText] = useState(draft.body_markdown)
  const [editing, setEditing] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<ApiRequestError | null>(null)
  // The first save of the template is allowed even unedited, to keep that version.
  const edited = text !== draft.body_markdown

  async function save() {
    setSaving(true)
    setError(null)
    try {
      await client.saveRecordsRequest(caseDetail.case_id, {
        expected_assessment_id: caseDetail.current_assessment.ref.assessment_id,
        body_markdown: text,
      })
      onSaved()
    } catch (caught) {
      setError(toApiRequestError(caught))
    } finally {
      setSaving(false)
    }
  }

  function download() {
    const blob = new Blob([text], { type: 'text/markdown' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `records-request-${caseDetail.case_id}.md`
    link.click()
    URL.revokeObjectURL(url)
  }

  return (
    <>
      <p className="muted">
        {draft.origin === 'template'
          ? 'Template filled by code from the assessment, your accepted findings and notes. It updates as you review until you save a version. Nothing is sent from the app.'
          : `Version ${draft.version}, saved by ${draft.saved_by} ${draft.saved_at ? formatUtc(draft.saved_at) : ''}. Nothing is sent from the app.`}
      </p>
      {editing ? (
        <label className="field">
          Records request (Markdown)
          <textarea
            className="draft"
            value={text}
            onChange={(event) => setText(event.target.value)}
            rows={14}
          />
        </label>
      ) : (
        <details className="records-preview" id="records-request-preview">
          <summary>{previewSummary(text)}</summary>
          <Preview markdown={text} />
        </details>
      )}
      <div className="actions">
        <button type="button" onClick={() => setEditing((value) => !value)}>
          {editing ? 'Preview' : 'Edit'}
        </button>
        <button type="button" onClick={save} disabled={saving || (!edited && draft.version > 0)}>
          {saving ? 'Saving…' : 'Save version'}
        </button>
        <button type="button" onClick={download}>
          Download .md
        </button>
      </div>
      {error && <WriteError error={error} onRefresh={onRefresh} />}
    </>
  )
}

/** One line that says what the request asks for, so the full text can stay folded. */
function previewSummary(markdown: string): string {
  const section = markdown.split(/^#+\s*Records to request\s*$/m)[1]?.split(/^#+\s/m)[0] ?? ''
  const count = (section.match(/^\s*[-*] \[[ xX]\]/gm) ?? []).length
  return count > 0
    ? `Show the request: ${count} record${count === 1 ? '' : 's'} to ask for, the checks and the evidence`
    : 'Show the request'
}

/** One editable records request per case, versioned on save. */
export function RecordsRequestEditor({
  client,
  caseDetail,
  reviewKey,
  onRefresh,
}: {
  client: ApiClient
  caseDetail: CaseDetail
  /** Changes when verdicts or notes change, so an unsaved template is rebuilt. */
  reviewKey: string
  onRefresh: () => void
}) {
  const { resource, reload } = useResource(
    (signal) => client.getRecordsRequest(caseDetail.case_id, signal),
    `${caseDetail.case_id}/${caseDetail.current_assessment.ref.assessment_id}/${reviewKey}`,
    { keepPrevious: true },
  )

  return (
    <section className="panel" id="records-request" aria-labelledby="records-request-title">
      <h2 id="records-request-title">Records request</h2>
      {resource.status === 'loading' && <p role="status">Loading the draft…</p>}
      {resource.status === 'error' && (
        <ErrorNotice error={resource.error} title="Cannot load the draft" onRetry={reload} />
      )}
      {resource.status === 'ready' && (
        <Editor
          // Remount on each saved version or rebuilt template, so the text starts from it.
          key={`${resource.data.version}:${resource.data.version === 0 ? resource.data.body_markdown : ''}`}
          client={client}
          caseDetail={caseDetail}
          draft={resource.data}
          onSaved={reload}
          onRefresh={onRefresh}
        />
      )}
    </section>
  )
}
