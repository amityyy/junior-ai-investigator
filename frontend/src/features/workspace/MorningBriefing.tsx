import type { Lane, QueueItem, QueueResponse, ReviewStatus, TriageCall } from '../../api/types'
import { formatUtc, PROVENANCE_LABELS } from '../runtime/runtimeLabels'
import { computeBriefing } from './briefing'
import { CALL_LABELS, LANE_LABELS, LANE_ORDER, RISK_LABELS, STATUS_LABELS } from './labels'
import { caseHref, queueHref } from './routing'

const LANE_HINTS: Record<Lane, string> = {
  priority_review: 'High risk. Review these first.',
  verify_next: 'Moderate risk, or held back by a safety check. A record decides these.',
  quick_review: 'Low risk. Confirm the AI and close.',
}

const STATUS_ORDER: ReviewStatus[] = [
  'no_further_siu_work',
  'escalated_for_review',
  'awaiting_evidence',
  'not_started',
]

/** How a lane is made up: the AI's calls in it, and low-risk cases a safety hold kept out of Quick review. */
function laneMakeup(items: QueueItem[], lane: Lane): string[] {
  const inLane = items.filter((item) => item.lane === lane)
  const held = inLane.filter((item) => lane === 'verify_next' && item.assessment.risk_level === 'low')
  const calls = new Map<TriageCall | 'fallback', number>()
  for (const item of inLane) {
    if (held.includes(item)) continue
    const key = item.assessment.triage_call ?? 'fallback'
    calls.set(key, (calls.get(key) ?? 0) + 1)
  }
  const lines = [...calls].map(([call, count]) =>
    call === 'fallback' ? `${count} rules-only fallback` : `${count} ${CALL_LABELS[call].toLowerCase()}`,
  )
  if (held.length > 0) {
    lines.push(`${held.length} low-risk, held for a safety check`)
  }
  return lines
}

function CaseChip({ caseId }: { caseId: string }) {
  return (
    <a className="case-chip" href={caseHref(caseId)}>
      {caseId}
    </a>
  )
}

/** The first screen: computed from the prepared queue, so it always matches it. */
export function MorningBriefing({ queue }: { queue: QueueResponse }) {
  const briefing = computeBriefing(queue)
  const provenance = PROVENANCE_LABELS[queue.batch.provenance]
  const reviewed = briefing.caseCount - briefing.progress.not_started
  const percent = (count: number) => (briefing.caseCount ? (count / briefing.caseCount) * 100 : 0)
  const disagreements = queue.items.filter((item) => briefing.disagreements.includes(item.case_id))

  return (
    <section className="panel briefing" aria-labelledby="briefing-title">
      <header className="briefing-head">
        <div>
          <h2 id="briefing-title">Morning briefing</h2>
          <p className="muted">
            {briefing.caseCount} referrals assessed by the AI {formatUtc(briefing.generatedAt)} ·{' '}
            {provenance}
            {briefing.fallbacks > 0 && ` · ${briefing.fallbacks} rules-only fallback`}
          </p>
        </div>
        <a className="button primary" href={queueHref({ lane: 'priority_review' })}>
          Start with Priority review →
        </a>
      </header>

      <h3>Your queue, by lane</h3>
      <ul className="lane-cards">
        {LANE_ORDER.map((lane) => (
          <li key={lane}>
            <a className={`lane-card lane-${lane}`} href={queueHref({ lane })}>
              <span className="lane-top">
                <span className="stat-number">{briefing.lanes[lane]}</span>
                <span className="lane-name">{LANE_LABELS[lane]}</span>
              </span>
              <span className="lane-hint">{LANE_HINTS[lane]}</span>
              <span className="lane-makeup">
                {laneMakeup(queue.items, lane).map((line) => (
                  <span key={line}>{line}</span>
                ))}
              </span>
            </a>
          </li>
        ))}
      </ul>
      <p className="muted small lane-note">
        Lanes follow the AI's risk level. A safety hold can keep a low-risk case out of Quick review;
        nothing is ever moved to a lower lane.
      </p>

      {(disagreements.length > 0 || briefing.dataProblems.length > 0) && (
        <>
          <h3>Needs your judgment first</h3>
          <div className="attention-grid">
            {disagreements.length > 0 && (
              <div className="attention tone-danger">
                <a className="attention-title" href={queueHref({ disagreements: true })}>
                  {disagreements.length} where the AI and the rule checklist disagree
                </a>
                <p className="attention-detail">
                  Every case is also scored by a fixed checklist of cutoffs, as a cross-check. Here
                  the AI chose a different risk level, so read its reasons before deciding.
                </p>
                <ul className="attention-cases">
                  {disagreements.map((item) => (
                    <li key={item.case_id}>
                      <CaseChip caseId={item.case_id} />
                      <span>
                        AI: <strong>{RISK_LABELS[item.assessment.risk_level]}</strong> · Checklist:{' '}
                        <strong>{RISK_LABELS[item.rule_baseline_risk]}</strong>
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {briefing.dataProblems.map((problem) => (
              <div key={problem.caseIds.join(',') + problem.message} className="attention tone-warning">
                <span className="attention-title">
                  Data to check:{' '}
                  {problem.caseIds.map((caseId, index) => (
                    <span key={caseId}>
                      {index > 0 && <span className="visually-hidden">, </span>}
                      <CaseChip caseId={caseId} />
                    </span>
                  ))}
                </span>
                <p className="attention-detail">{problem.message}</p>
              </div>
            ))}
          </div>
        </>
      )}

      {briefing.patterns.length > 0 && (
        <>
          <h3>Patterns across cases</h3>
          <ul className="attention-cases">
            {briefing.patterns.map((pattern) => (
              <li key={pattern.tag}>
                <span className="badge">{pattern.tag}</span>
                {pattern.caseIds.map((caseId) => (
                  <CaseChip key={caseId} caseId={caseId} />
                ))}
              </li>
            ))}
          </ul>
        </>
      )}

      <h3>
        Progress <span className="progress-count">{reviewed} of {briefing.caseCount} decided</span>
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
    </section>
  )
}
