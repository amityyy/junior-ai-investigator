import type { ApiRequestError } from '../../api/errors'

/** A failed request: what happened, what to do next, and the request ID to report. */
export function ErrorNotice({
  error,
  title,
  onRetry,
  retryLabel = 'Try again',
}: {
  error: ApiRequestError
  title: string
  onRetry?: () => void
  retryLabel?: string
}) {
  const notReady = error.code === 'assessments_not_ready'
  return (
    <section className={`panel ${notReady ? 'tone-neutral' : 'tone-danger'}`} role="alert">
      <h2>{notReady ? 'No assessments loaded yet' : title}</h2>
      <p>{error.message}</p>
      {error.requestId && (
        <p className="request-id">
          Request ID: <code>{error.requestId}</code>
        </p>
      )}
      {onRetry && (
        <button type="button" onClick={onRetry}>
          {retryLabel}
        </button>
      )}
    </section>
  )
}
