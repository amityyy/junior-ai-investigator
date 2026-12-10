import { useEffect, useState, type ChangeEvent, type FormEvent } from 'react'

import type { ApiClient } from '../../api/client'
import { ApiRequestError } from '../../api/errors'
import type { ChatMessage, ChatThread } from '../../api/types'
import './conversation.css'

export interface ConversationPanelProps {
  client: ApiClient
  caseId: string
  /** The assessment on screen; questions are answered about this exact version. */
  assessmentId: string
  onOpenCitation: (citationId: string) => void
  /** Called with the newest version after a reassessment, or when the screen is stale. */
  onAssessmentChanged?: (assessmentId: string) => void
}

const REPLY_KIND: Record<NonNullable<ChatMessage['reply_kind']>, string> = {
  answer: 'Answer',
  clarify: 'Needs clarification',
  not_available: 'Not available',
  updated_view: 'Updated view',
}

interface Attached {
  documentId: string
  title: string
}

type Load =
  | { status: 'loading' }
  | { status: 'error'; error: ApiRequestError }
  | { status: 'ready'; thread: ChatThread }

function asApiError(error: unknown): ApiRequestError {
  if (error instanceof ApiRequestError) return error
  return new ApiRequestError({
    code: 'unexpected_response',
    message: 'Something went wrong.',
    status: null,
    requestId: null,
    retryable: true,
  })
}

function ErrorNote({ error }: { error: ApiRequestError }) {
  return (
    <div className="chat-error" role="alert">
      <p>{error.message}</p>
      {error.requestId && (
        <p className="request-id">
          Request ID: <code>{error.requestId}</code>
        </p>
      )}
    </div>
  )
}

function Message({
  message,
  assessmentId,
  onOpenCitation,
}: {
  message: ChatMessage
  assessmentId: string
  onOpenCitation: (citationId: string) => void
}) {
  if (message.role === 'marker') {
    return <li className="chat-marker">{message.text}</li>
  }
  if (message.role === 'investigator') {
    return (
      <li className="chat-message chat-investigator">
        <span className="chat-author">You</span>
        <p>{message.text}</p>
        {message.document_ids.length > 0 && (
          <p className="chat-meta">Attached: {message.document_ids.join(', ')}</p>
        )}
      </li>
    )
  }
  // Unconnected sources stay visible, so "no data" is never read as "no problem".
  const unavailable = message.sources_checked.filter((s) => s.status !== 'available')
  return (
    <li className="chat-message chat-assistant">
      <span className="chat-author">
        AI · {message.reply_kind ? REPLY_KIND[message.reply_kind] : 'Reply'}
      </span>
      {message.assessment_id !== assessmentId && (
        <p className="chat-meta">About an earlier assessment version.</p>
      )}
      <p>{message.text}</p>
      {message.suggested_step && (
        <p>
          <strong>Suggested step:</strong> {message.suggested_step}
        </p>
      )}
      {message.citations.length > 0 && (
        <ul className="chat-citations" aria-label="Citations">
          {message.citations.map((citation) => (
            <li key={citation.citation_id}>
              <button type="button" onClick={() => onOpenCitation(citation.citation_id)}>
                {citation.label}
              </button>
            </li>
          ))}
        </ul>
      )}
      {unavailable.length > 0 && (
        <p className="chat-meta">
          Checked but not available:{' '}
          {unavailable
            .map((s) => `${s.display_name} (${(s.reason_code ?? s.status).replaceAll('_', ' ')})`)
            .join(', ')}
        </p>
      )}
    </li>
  )
}

/** The Ask this case panel: questions about the version on screen, and reassessment.
 *  Chat explains and points to evidence; it never records a review decision. */
export function ConversationPanel({
  client,
  caseId,
  assessmentId,
  onOpenCitation,
  onAssessmentChanged,
}: ConversationPanelProps) {
  const [load, setLoad] = useState<Load>({ status: 'loading' })
  const [question, setQuestion] = useState('')
  const [pending, setPending] = useState<'ask' | 'reassess' | null>(null)
  const [error, setError] = useState<ApiRequestError | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [attached, setAttached] = useState<Attached[]>([])
  const [uploading, setUploading] = useState(false)
  const [uploadNote, setUploadNote] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    client.getChat(caseId, controller.signal).then(
      (thread) => setLoad({ status: 'ready', thread }),
      (failure: unknown) => {
        if (!controller.signal.aborted) setLoad({ status: 'error', error: asApiError(failure) })
      },
    )
    return () => controller.abort()
  }, [client, caseId, attempt])

  if (load.status === 'loading') {
    return (
      <section className="panel" aria-label="Ask this case">
        <p role="status">Loading the conversation…</p>
      </section>
    )
  }
  if (load.status === 'error') {
    return (
      <section className="panel tone-danger" aria-label="Ask this case">
        <ErrorNote error={load.error} />
        <button
          type="button"
          onClick={() => {
            setLoad({ status: 'loading' })
            setAttempt((n) => n + 1)
          }}
        >
          Try again
        </button>
      </section>
    )
  }

  const { thread } = load
  const live = thread.live_ai.enabled
  const append = (messages: ChatMessage[]) =>
    setLoad({
      status: 'ready',
      thread: { ...thread, messages: [...thread.messages, ...messages] },
    })

  async function ask(event: FormEvent) {
    event.preventDefault()
    const text = question.trim()
    if (!text) return
    setPending('ask')
    setError(null)
    try {
      const turn = await client.sendChat(caseId, {
        message: text,
        assessmentId,
        documentIds: attached.map((doc) => doc.documentId),
      })
      append([turn.question, turn.reply])
      setQuestion('')
      setAttached([])
      setUploadNote(null)
    } catch (failure) {
      // The question stays in the box, so retrying is one click.
      setError(asApiError(failure))
    } finally {
      setPending(null)
    }
  }

  async function attach(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setUploading(true)
    setError(null)
    try {
      const result = await client.uploadDocument(caseId, { file, fileName: file.name })
      const { document } = result
      setAttached((docs) =>
        docs.some((d) => d.documentId === document.document_id)
          ? docs
          : [...docs, { documentId: document.document_id, title: document.title }],
      )
      // Uploads are evidence the investigator supplied; warnings stay visible before asking.
      const warnings = document.warnings.map((w) => w.message)
      setUploadNote(
        [result.duplicate ? 'Already on this case; attached the saved copy.' : null, ...warnings]
          .filter(Boolean)
          .join(' ') || null,
      )
    } catch (failure) {
      setError(asApiError(failure))
    } finally {
      setUploading(false)
    }
  }

  async function reassess() {
    setPending('reassess')
    setError(null)
    try {
      const result = await client.reassess(caseId, assessmentId)
      append([result.marker])
      onAssessmentChanged?.(result.current.ref.assessment_id)
    } catch (failure) {
      const apiError = asApiError(failure)
      setError(apiError)
      const current = apiError.details.current_assessment_id
      if (apiError.code === 'stale_assessment' && current) onAssessmentChanged?.(current)
    } finally {
      setPending(null)
    }
  }

  return (
    <section className="panel chat-panel" aria-labelledby="chat-title">
      <h2 id="chat-title">Ask this case</h2>
      <p className="chat-meta">
        Answers explain the assessment on screen and cite its evidence. Chat never changes your
        review decisions.
      </p>
      {!live && (
        <p className="chat-meta" role="note">
          Live AI is off, so new questions and reassessment are unavailable. Earlier messages stay
          readable.
        </p>
      )}
      {thread.messages.length > 0 ? (
        <ol className="chat-messages">
          {thread.messages.map((message) => (
            <Message
              key={message.message_id}
              message={message}
              assessmentId={assessmentId}
              onOpenCitation={onOpenCitation}
            />
          ))}
        </ol>
      ) : (
        <p className="chat-meta">No questions yet.</p>
      )}
      {error && <ErrorNote error={error} />}
      <form className="chat-form" onSubmit={ask}>
        <label htmlFor="chat-question">Your question</label>
        <textarea
          id="chat-question"
          value={question}
          maxLength={2000}
          rows={3}
          disabled={!live || pending !== null}
          onChange={(event) => setQuestion(event.target.value)}
        />
        <div className="chat-attach">
          <label htmlFor="chat-document">Attach a document (PDF, image or text)</label>
          <input
            id="chat-document"
            type="file"
            accept=".pdf,.png,.jpg,.jpeg,.txt"
            disabled={uploading || pending !== null}
            onChange={attach}
          />
          {uploading && <span role="status">Uploading…</span>}
          {attached.length > 0 && (
            <ul className="chat-attached" aria-label="Attached documents">
              {attached.map((doc) => (
                <li key={doc.documentId}>
                  {doc.title} ({doc.documentId}){' '}
                  <button
                    type="button"
                    aria-label={`Remove ${doc.title}`}
                    onClick={() =>
                      setAttached((docs) => docs.filter((d) => d.documentId !== doc.documentId))
                    }
                  >
                    ×
                  </button>
                </li>
              ))}
            </ul>
          )}
          {uploadNote && <p className="chat-meta">{uploadNote}</p>}
        </div>
        <div className="chat-actions">
          <button type="submit" disabled={!live || pending !== null || !question.trim()}>
            {pending === 'ask' ? 'Asking…' : 'Ask'}
          </button>
          <button type="button" disabled={!live || pending !== null} onClick={reassess}>
            {pending === 'reassess' ? 'Reassessing…' : 'Reassess with current evidence'}
          </button>
        </div>
        <p className="chat-meta">
          Reassessment adds a new version that reads uploaded documents. Earlier versions and your
          review stay as they are.
        </p>
      </form>
    </section>
  )
}
