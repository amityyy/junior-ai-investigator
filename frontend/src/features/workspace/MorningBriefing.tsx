import type { QueueResponse } from '../../api/types'
import { formatUtc, PROVENANCE_LABELS } from '../runtime/runtimeLabels'
import { computeBriefing } from './briefing'
import { CALL_LABELS, LANE_LABELS, LANE_ORDER, STATUS_LABELS } from './labels'
import { caseHref, queueHref } from './routing'

function CaseLinks({ caseIds }: { caseIds: string[] }) {
  return (
    <span className="case-links">
      {caseIds.map((caseId, index) => (
        <span key={caseId}>
          {index > 0 && ', '}
          <a href={caseHref(caseId)}>{caseId}</a>
        </span>
      ))}
    </span>
  )
}

/** The first screen: computed from the prepared queue, so it always matches it. */
export function MorningBriefing({ queue }: { queue: QueueResponse }) {
  const briefing = computeBriefing(queue)
  const provenance = PROVENANCE_LABELS[queue.batch.provenance]

  return (
    <section className="panel briefing" aria-labelledby="briefing-title">
      <h2 id="briefing-title">Morning briefing</h2>
      <p className="muted">
        {briefing.caseCount} referrals prepared {formatUtc(briefing.generatedAt)}. {provenance}.
      </p>

      <h3>The AI's calls</h3>
      <ul className="stat-list">
        {(Object.keys(CALL_LABELS) as Array<keyof typeof CALL_LABELS>).map((call) => (
          <li key={call}>
            <strong>{briefing.calls[call]}</strong> {CALL_LABELS[call]}
          </li>
        ))}
        {briefing.fallbacks > 0 && (
          <li>
            <strong>{briefing.fallbacks}</strong> rules-only fallback (AI draft unavailable)
          </li>
        )}
      </ul>

      <h3>Lanes</h3>
      <ul className="stat-list">
        {LANE_ORDER.map((lane) => (
          <li key={lane}>
            <a href={queueHref({ lane })}>
              <strong>{briefing.lanes[lane]}</strong> {LANE_LABELS[lane]}
            </a>
          </li>
        ))}
      </ul>

      <h3>Look at these first</h3>
      <ul className="plain-list">
        <li>
          <a href={queueHref({ disagreements: true })}>
            <strong>{briefing.disagreements.length}</strong> where the AI and the rules disagree
          </a>
          {briefing.disagreements.length > 0 && (
            <>
              : <CaseLinks caseIds={briefing.disagreements} />
            </>
          )}
        </li>
        {briefing.dataProblems.map((problem) => (
          <li key={problem.caseIds.join(',') + problem.message}>
            Data to check: <CaseLinks caseIds={problem.caseIds} /> — {problem.message}
          </li>
        ))}
        {briefing.patterns.map((pattern) => (
          <li key={pattern.tag}>
            Pattern “{pattern.tag}”: <CaseLinks caseIds={pattern.caseIds} />
          </li>
        ))}
      </ul>

      <h3>Progress</h3>
      <ul className="stat-list">
        {(Object.keys(STATUS_LABELS) as Array<keyof typeof STATUS_LABELS>).map((status) => (
          <li key={status}>
            <strong>{briefing.progress[status]}</strong> {STATUS_LABELS[status]}
          </li>
        ))}
      </ul>

      <p className="suggestion">
        Suggested order: disagreements first, then <a href={queueHref({ lane: 'priority_review' })}>Priority review</a>,
        then <a href="#/quick-review">Quick review</a>. Time saved is not measured.
      </p>
    </section>
  )
}
