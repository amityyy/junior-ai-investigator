import type { ApiClient } from '../../api/client'
import { describeAssessments, describeLiveAI, type StatusLine } from './runtimeLabels'
import { useRuntimeInfo } from './useRuntimeInfo'
import './runtime.css'

function Chip({ label, line }: { label: string; line: StatusLine }) {
  // The detail is a tooltip for sighted users and read out in full by screen readers.
  return (
    <li className={`status-chip tone-${line.tone}`} title={line.detail}>
      <span className="status-dot" aria-hidden="true" />
      <span className="status-chip-label">{label}</span>
      <strong>{line.title}</strong>
      <span className="visually-hidden">. {line.detail}</span>
    </li>
  )
}

/** Compact header status: API reachability, which assessments are loaded and whether live AI is on. */
export function RuntimeStatus({ client }: { client: ApiClient }) {
  const { state, reload } = useRuntimeInfo(client)

  if (state.status === 'loading') {
    return (
      <p className="status-chips-loading" role="status">
        Connecting to the API…
      </p>
    )
  }

  if (state.status === 'error') {
    const { error } = state
    return (
      <section className="status-error" role="alert" aria-labelledby="runtime-error-title">
        <strong id="runtime-error-title">Cannot load system status</strong>
        <span>{error.message}</span>
        {error.requestId && (
          <span className="request-id">
            Request ID: <code>{error.requestId}</code>
          </span>
        )}
        <button type="button" onClick={reload}>
          Try again
        </button>
      </section>
    )
  }

  const { runtime } = state
  return (
    <ul className="status-chips" aria-label="System status">
      <Chip
        label="API"
        line={{
          title: 'Connected',
          detail: `Backend version ${runtime.app_version}.`,
          tone: 'positive',
        }}
      />
      <Chip label="Assessments" line={describeAssessments(runtime.assessments)} />
      <Chip label="AI" line={describeLiveAI(runtime.live_ai)} />
    </ul>
  )
}
