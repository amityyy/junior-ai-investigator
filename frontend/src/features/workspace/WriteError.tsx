import type { ApiRequestError } from '../../api/errors'

/** Explains a failed save. Every review write is all-or-nothing on the server. */
export function WriteError({
  error,
  onRefresh,
}: {
  error: ApiRequestError
  onRefresh: () => void
}) {
  if (error.code === 'stale_assessment') {
    // Refreshing loads the current assessment; the investigator then decides again.
    return (
      <div className="notice tone-warning" role="alert">
        <p>
          <strong>Nothing was saved.</strong> This case changed since you opened it: the assessment
          on screen is no longer the current one.
        </p>
        <button type="button" onClick={onRefresh}>
          Refresh the case
        </button>
      </div>
    )
  }
  return (
    <div className="notice tone-danger" role="alert">
      <p>
        <strong>Nothing was saved.</strong> {error.message}
      </p>
      {error.fieldIssues.length > 0 && (
        <ul>
          {error.fieldIssues.map((issue) => (
            <li key={issue.location}>{issue.message}</li>
          ))}
        </ul>
      )}
      {error.requestId && (
        <p className="request-id">
          Request ID: <code>{error.requestId}</code>
        </p>
      )}
    </div>
  )
}
