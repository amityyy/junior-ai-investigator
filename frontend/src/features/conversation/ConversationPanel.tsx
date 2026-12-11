import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
  type KeyboardEvent,
} from 'react'

import type { ApiClient } from '../../api/client'
import { ApiRequestError } from '../../api/errors'
import type { ChatMessage, ChatThread } from '../../api/types'
import { readable, relevantGaps } from './chatText'
import './conversation.css'

export interface ConversationPanelProps {
  client: ApiClient
  caseId: string
  /** The assessment on screen; questions are answered about this exact version. */
  assessmentId: string
  onOpenCitation: (citationId: string) => void
  /** Called with the newest version after a reassessment, or when the screen is stale. */
  onAssessmentChanged?: (assessmentId: string) => void
  /** Questions built from this case's assessment; generic ones are used when absent. */
  starters?: string[]
}

const REPLY_KIND: Record<NonNullable<ChatMessage['reply_kind']>, string> = {
  answer: 'Answer',
  clarify: 'Needs clarification',
  not_available: 'Not available',
  updated_view: 'Updated view',
}

const STARTERS = [
  'Why this risk level?',
  'What should I check first?',
  'Have the payments been checked?',
]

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

const versionOf = (assessmentId: string | null) => assessmentId?.match(/_v(\d+)_/)?.[1]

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

function Citations({
  message,
  onOpenCitation,
}: {
  message: ChatMessage
  onOpenCitation: (citationId: string) => void
}) {
  return (
    <details className="chat-sources">
      <summary>
        Sources ({message.citations.length})
      </summary>
      <ul className="chat-citations" aria-label="Citations">
        {message.citations.map((citation) => (
          <li key={citation.citation_id}>
            <button type="button" onClick={() => onOpenCitation(citation.citation_id)}>
              {citation.label}
            </button>
          </li>
        ))}
      </ul>
    </details>
  )
}

function Message({
  message,
  question,
  assessmentId,
  onOpenCitation,
}: {
  message: ChatMessage
  /** The investigator's question this reply answers, used to pick relevant source gaps. */
  question: string
  assessmentId: string
  onOpenCitation: (citationId: string) => void
}) {
  if (message.role === 'marker') {
    return <li className="chat-marker">{message.text}</li>
  }
  if (message.role === 'investigator') {
    return (
      <li className="chat-row chat-row-you">
        <div className="chat-message chat-investigator">
          <p>{message.text}</p>
          {message.document_ids.length > 0 && (
            <p className="chat-attached-note">📎 {message.document_ids.join(', ')}</p>
          )}
        </div>
      </li>
    )
  }
  // A source the question depends on stays visible when unconnected, so "no data" is never
  // read as "no problem"; unrelated gaps are not repeated on every reply.
  const unavailable = relevantGaps(message, question)
  const labels = new Map(message.citations.map((c) => [c.citation_id, c.label]))
  const version = versionOf(message.assessment_id)
  return (
    <li className="chat-row chat-row-ai">
      <span className="chat-avatar" aria-hidden="true">
        AI
      </span>
      <div className="chat-message chat-assistant">
        <span className="chat-author">
          {message.reply_kind ? REPLY_KIND[message.reply_kind] : 'Reply'}
          {message.assessment_id !== assessmentId && version && ` · about v${version}`}
        </span>
        <p>{readable(message.text, labels)}</p>
        {message.suggested_step && (
          <p className="chat-step">
            <strong>Suggested step:</strong> {readable(message.suggested_step, labels)}
          </p>
        )}
        {message.citations.length > 0 && (
          <Citations message={message} onOpenCitation={onOpenCitation} />
        )}
        {unavailable.length > 0 && (
          <p className="chat-meta">
            Not checked (unknown, not clean):{' '}
            {unavailable
              .map((s) => `${s.display_name} (${(s.reason_code ?? s.status).replaceAll('_', ' ')})`)
              .join(', ')}
          </p>
        )}
      </div>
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
  starters = STARTERS,
}: ConversationPanelProps) {
  const [load, setLoad] = useState<Load>({ status: 'loading' })
  const [question, setQuestion] = useState('')
  const [pending, setPending] = useState<'ask' | 'reassess' | null>(null)
  const [error, setError] = useState<ApiRequestError | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [attached, setAttached] = useState<Attached[]>([])
  const [uploading, setUploading] = useState(false)
  const [uploadNote, setUploadNote] = useState<string | null>(null)
  const scroller = useRef<HTMLDivElement>(null)
  const messageCount = load.status === 'ready' ? load.thread.messages.length : 0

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

  // Keep the newest message in view, like any chat.
  useEffect(() => {
    const element = scroller.current
    if (element) element.scrollTop = element.scrollHeight
  }, [messageCount, pending])

  if (load.status === 'loading') {
    return (
      <section className="panel chat-panel" aria-label="Ask this case">
        <p role="status">Loading the conversation…</p>
      </section>
    )
  }
  if (load.status === 'error') {
    return (
      <section className="panel chat-panel tone-danger" aria-label="Ask this case">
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
  const busy = pending !== null || uploading
  // Without live AI and with nothing saved, the composer would only take space from the case.
  if (!live && thread.messages.length === 0) {
    return (
      <section className="panel chat-panel chat-panel-off" aria-labelledby="chat-title">
        <h2 id="chat-title">Ask this case</h2>
        <p className="chat-off" role="note">
          Live AI is off, so cited questions and reassessment are unavailable. The prepared
          assessment, its sources and every review action work without it.
        </p>
      </section>
    )
  }
  const append = (messages: ChatMessage[]) =>
    setLoad({
      status: 'ready',
      thread: { ...thread, messages: [...thread.messages, ...messages] },
    })

  async function send(text: string) {
    if (!text.trim() || busy) return
    setPending('ask')
    setError(null)
    try {
      const turn = await client.sendChat(caseId, {
        message: text.trim(),
        assessmentId,
        documentIds: attached.map((doc) => doc.documentId),
      })
      append([turn.question, turn.reply])
      setQuestion('')
      setAttached([])
      setUploadNote(null)
    } catch (failure) {
      // The question stays in the box, so retrying is one click.
      setQuestion(text)
      setError(asApiError(failure))
    } finally {
      setPending(null)
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    void send(question)
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter sends; Shift+Enter starts a new line.
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      void send(question)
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
      <header className="chat-head">
        <div>
          <h2 id="chat-title">Ask this case</h2>
          <p className="chat-sub">Cited answers about this assessment. Never changes your decisions.</p>
        </div>
        <button
          type="button"
          className="chat-reassess"
          aria-label="Reassess with current evidence"
          title="Make a new AI assessment version that also reads uploaded documents. Earlier versions and your review stay."
          disabled={!live || busy}
          onClick={reassess}
        >
          {pending === 'reassess' ? 'Reassessing…' : '↻ Reassess'}
        </button>
      </header>

      <div className="chat-scroll" ref={scroller}>
        {thread.messages.length > 0 ? (
          <ol className="chat-messages">
            {thread.messages.map((message, index) => (
              <Message
                key={message.message_id}
                message={message}
                question={
                  thread.messages
                    .slice(0, index)
                    .findLast((m) => m.role === 'investigator')?.text ?? ''
                }
                assessmentId={assessmentId}
                onOpenCitation={onOpenCitation}
              />
            ))}
          </ol>
        ) : (
          <div className="chat-empty">
            <div className="chat-row chat-row-ai">
              <span className="chat-avatar" aria-hidden="true">
                AI
              </span>
              <div className="chat-message chat-assistant">
                <p>
                  I can explain this assessment, point to the evidence behind it, or read a document
                  you attach.
                </p>
              </div>
            </div>
            {live && (
              <div className="chat-starters" aria-label="Suggested questions">
                {starters.map((starter) => (
                  <button key={starter} type="button" disabled={busy} onClick={() => send(starter)}>
                    {starter}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        {pending === 'ask' && (
          <div className="chat-row chat-row-ai" role="status">
            <span className="chat-avatar" aria-hidden="true">
              AI
            </span>
            <div className="chat-message chat-assistant chat-typing">Checking the case…</div>
          </div>
        )}
      </div>

      {live && thread.messages.length > 0 && !busy && (
        <div className="chat-starters chat-starters-inline" aria-label="Suggested questions">
          {starters.slice(0, 3).map((starter) => (
            <button key={starter} type="button" onClick={() => send(starter)}>
              {starter}
            </button>
          ))}
        </div>
      )}
      {error && <ErrorNote error={error} />}
      {!live && (
        <p className="chat-off" role="note">
          Live AI is off, so new questions and reassessment are unavailable. Earlier messages stay
          readable.
        </p>
      )}

      <form className="chat-composer" onSubmit={submit}>
        {attached.length > 0 && (
          <ul className="chat-attached" aria-label="Attached documents">
            {attached.map((doc) => (
              <li key={doc.documentId}>
                📎 {doc.title} ({doc.documentId})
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
        <textarea
          aria-label="Your question"
          placeholder={live ? 'Ask about this case…' : 'Live AI is off'}
          value={question}
          maxLength={2000}
          rows={2}
          disabled={!live || busy}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={onKeyDown}
        />
        <div className="chat-composer-bar">
          <label className={`chat-attach ${!live || busy ? 'disabled' : ''}`}>
            {uploading ? 'Uploading…' : '📎 Attach'}
            <input
              className="visually-hidden"
              type="file"
              aria-label="Attach a document (PDF, image or text)"
              accept=".pdf,.png,.jpg,.jpeg,.txt"
              disabled={!live || busy}
              onChange={attach}
            />
          </label>
          <span className="chat-hint">Enter to send · Shift+Enter for a new line</span>
          <button type="submit" disabled={!live || busy || !question.trim()}>
            {pending === 'ask' ? 'Sending…' : 'Send'}
          </button>
        </div>
      </form>
    </section>
  )
}
