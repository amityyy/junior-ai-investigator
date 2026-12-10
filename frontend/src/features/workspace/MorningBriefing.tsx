import type { Lane, QueueResponse, ReviewStatus, TriageCall } from '../../api/types'
import { formatUtc, PROVENANCE_LABELS } from '../runtime/runtimeLabels'
import { computeBriefing } from './briefing'
import { CALL_LABELS, LANE_LABELS, LANE_ORDER, STATUS_LABELS } from './labels'
import { caseHref, queueHref } from './routing'

const CALL_TONES: Record<TriageCall, string> = {
  likely_false_positive: 'positive',
  needs_verification: 'warning',
  likely_genuine_concern: 'danger',
}

const LANE_HINTS: Record<Lane, string> = {
  priority_review: 'Highest review priority. Start here.',
  verify_next: 'A record check decides these.',
  quick_review: 'Likely false positives to confirm and close.',
}

const STATUS_ORDER: ReviewStatus[] = [
  'no_further_siu_work',
  'escalated_for_review',
  'awaiting_evidence',
  'not_started',
]

function CaseLinks({ caseIds }: { caseIds: string[] }) {
  return (
    <span className="case-links">
      {caseIds.map((caseId, index) => (
        <span key={caseId}>
          {index > 0 && <span className="visually-hidden">, </span>}
          <a className="case-chip" href={caseHref(caseId)}>
            {caseId}
          </a>
        </span>
      ))}
    </span>
  )
}

/** The first screen: computed from the prepared queue, so it always matches it. */
export function MorningBriefing({ queue }: { queue: QueueResponse }) {
  const briefing = computeBriefing(queue)
  const provenance = PROVENANCE_LABELS[queue.batch.provenance]
  const reviewed = briefing.caseCount - briefing.progress.not_started
  const percent = (count: number) => (briefing.caseCount ? (count / briefing.caseCount) * 100 : 0)

  return (
    <section className="panel briefing" aria-labelledby="briefing-title">
      <header className="briefing-head">
        <div>
          <h2 id="briefing-title">Morning briefing</h2>
          <p className="muted">
            {briefing.caseCount} referrals prepared {formatUtc(briefing.generatedAt)} ·{' '}
            {provenance}
          </p>
        </div>
        <a className="button primary" href={queueHref({ lane: 'priority_review' })}>
          Start with Priority review →
        </a>
      </header>

      <div className="briefing-grid">
        <div>
          <h3>The AI's calls</h3>
          <ul className="stat-cards">
            {(Object.keys(CALL_LABELS) as TriageCall[]).map((call) => (
              <li key={call} className={`stat-card tone-${CALL_TONES[call]}`}>
                <span className="stat-number">{briefing.calls[call]}</span>
                <span className="stat-label">{CALL_LABELS[call]}</span>
              </li>
            ))}
            {briefing.fallbacks > 0 && (
              <li className="stat-card tone-neutral">
                <span className="stat-number">{briefing.fallbacks}</span>
                <span className="stat-label">Rules-only fallback (AI draft unavailable)</span>
              </li>
            )}
          </ul>
        </div>
        <div>
          <h3>Lanes</h3>
          <ul className="lane-cards">
            {LANE_ORDER.map((lane) => (
              <li key={lane}>
                <a className={`lane-card lane-${lane}`} href={queueHref({ lane })}>
                  <span className="stat-number">{briefing.lanes[lane]}</span>
                  <span className="lane-name">{LANE_LABELS[lane]}</span>
                  <span className="lane-hint">{LANE_HINTS[lane]}</span>
                </a>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <h3>Look at these first</h3>
      <ul className="attention-list">
        <li className="attention tone-danger">
          <a href={queueHref({ disagreements: true })}>
            <strong>{briefing.disagreements.length}</strong> where the AI and the rules disagree
          </a>
          {briefing.disagreements.length > 0 && <CaseLinks caseIds={briefing.disagreements} />}
        </li>
        {briefing.dataProblems.map((problem) => (
          <li key={problem.caseIds.join(',') + problem.message} className="attention tone-warning">
            Data to check: <CaseLinks caseIds={problem.caseIds} />
            <span className="attention-detail">{problem.message}</span>
          </li>
        ))}
        {briefing.patterns.map((pattern) => (
          <li key={pattern.tag} className="attention">
            Pattern “{pattern.tag}”: <CaseLinks caseIds={pattern.caseIds} />
          </li>
        ))}
      </ul>

      <h3>
        Progress <span className="progress-count">{reviewed} of {briefing.caseCount} reviewed</span>
      </h3>
      <div className="progress-bar" aria-hidden="true">
        {STATUS_ORDER.map((status) => (
          <span
            key={status}
            className={`progress-segment status-${status}`}
            style={{ width: `${percent(briefing.progress[status])}%` }}
          />
        ))}
      </div>
      <ul className="progress-legend">
        {STATUS_ORDER.map((status) => (
          <li key={status}>
            <span className={`legend-dot status-${status}`} aria-hidden="true" />
            <strong>{briefing.progress[status]}</strong> {STATUS_LABELS[status]}
          </li>
        ))}
      </ul>

      <p className="suggestion">
        Suggested order: disagreements first, then{' '}
        <a href={queueHref({ lane: 'priority_review' })}>Priority review</a>, then{' '}
        <a href="#/quick-review">Quick review</a>. Time saved is not measured.
      </p>
    </section>
  )
}
