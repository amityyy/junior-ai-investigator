import { useState } from 'react'

import type { ApiClient } from '../../api/client'
import type { ApiRequestError } from '../../api/errors'
import type { CaseDetail, RecordsRequestDraft } from '../../api/types'
import { formatUtc } from '../runtime/runtimeLabels'
import { ErrorNotice } from './ErrorNotice'
import { toApiRequestError, useResource } from './useResource'
import { WriteError } from './WriteError'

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
      <label className="field">
        Records request (Markdown)
        <textarea
          className="draft"
          value={text}
          onChange={(event) => setText(event.target.value)}
          rows={14}
        />
      </label>
      <div className="actions">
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
    <section className="panel" aria-labelledby="records-request-title">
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
