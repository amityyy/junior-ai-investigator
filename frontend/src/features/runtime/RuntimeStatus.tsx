import type { ApiClient } from '../../api/client'
import { describeAssessments, describeLiveAI, type StatusLine } from './runtimeLabels'
import { useRuntimeInfo } from './useRuntimeInfo'

function StatusRow({ label, line }: { label: string; line: StatusLine }) {
  return (
    <div className={`status-row tone-${line.tone}`}>
      <dt>{label}</dt>
      <dd>
        <strong>{line.title}</strong>
        <span>{line.detail}</span>
      </dd>
    </div>
  )
}

/** Shows whether the API is reachable, which assessments are loaded and whether live AI is on. */
export function RuntimeStatus({ client }: { client: ApiClient }) {
  const { state, reload } = useRuntimeInfo(client)

  if (state.status === 'loading') {
    return (
      <p className="runtime-loading" role="status">
        Connecting to the API…
      </p>
    )
  }

  if (state.status === 'error') {
    const { error } = state
    return (
      <section className="panel tone-danger" role="alert" aria-labelledby="runtime-error-title">
        <h2 id="runtime-error-title">Cannot load system status</h2>
        <p>{error.message}</p>
        {error.requestId && (
          <p className="request-id">
            Request ID: <code>{error.requestId}</code>
          </p>
        )}
        <button type="button" onClick={reload}>
          Try again
        </button>
      </section>
    )
  }

  const { runtime } = state
  return (
    <section className="panel" aria-labelledby="runtime-title">
      <h2 id="runtime-title">System status</h2>
      <dl className="status-list">
        <StatusRow
          label="API"
          line={{
            title: 'Connected',
            detail: `Backend version ${runtime.app_version}.`,
            tone: 'positive',
          }}
        />
        <StatusRow label="Assessments" line={describeAssessments(runtime.assessments)} />
        <StatusRow label="Live AI" line={describeLiveAI(runtime.live_ai)} />
      </dl>
    </section>
  )
}
