import type { QueueItem, QueueResponse } from '../../api/types'
import {
  aiDisagreesWithRules,
  callLabel,
  HOLD_LABELS,
  LANE_LABELS,
  LANE_ORDER,
  RISK_LABELS,
  STATUS_LABELS,
} from './labels'
import { caseHref, queueHref, type QueueFilter } from './routing'

function QueueRow({ item }: { item: QueueItem }) {
  const { assessment } = item
  return (
    <tr>
      <td>
        <a className="case-id" href={caseHref(item.case_id)}>
          {item.case_id}
        </a>
        <div className="muted small">{item.care_type}</div>
      </td>
      <td>
        <strong className="call-text">{callLabel(assessment)}</strong>
        <div className="risk-line">
          <span className={`risk-pill risk-${assessment.risk_level}`}>
            Risk {RISK_LABELS[assessment.risk_level]}
          </span>
          {assessment.confidence && (
            <span className="muted small">{assessment.confidence} confidence</span>
          )}
        </div>
        {aiDisagreesWithRules(item) && (
          <span className="badge tone-warning">
            Checklist says {RISK_LABELS[item.rule_baseline_risk]}
          </span>
        )}
      </td>
      <td>
        <div>{assessment.takeaway}</div>
        {assessment.first_step && (
          <div className="muted small first-step">First step: {assessment.first_step}</div>
        )}
        {item.pattern_tags.map((tag) => (
          <span key={tag} className="badge">
            {tag}
          </span>
        ))}
      </td>
      <td>
        <span className={`badge status-${item.review_status}`}>
          {STATUS_LABELS[item.review_status]}
        </span>
        {item.holds.map((hold) => (
          <div key={hold.code} className="hold" title={hold.message}>
            Hold: {HOLD_LABELS[hold.code]}
          </div>
        ))}
      </td>
    </tr>
  )
}

/** The prepared queue by lane. Quick review is listed like any other lane, never hidden. */
export function QueueView({ queue, filter }: { queue: QueueResponse; filter: QueueFilter }) {
  const items = queue.items.filter(
    (item) =>
      (!filter.lane || item.lane === filter.lane) &&
      (!filter.disagreements || aiDisagreesWithRules(item)),
  )
  const lanes = filter.lane ? [filter.lane] : LANE_ORDER

  return (
    <section className="panel queue" aria-labelledby="queue-title">
      <h2 id="queue-title">Queue</h2>
      <nav className="filters" aria-label="Queue filters">
        <a href={queueHref()} aria-current={!filter.lane && !filter.disagreements ? 'page' : undefined}>
          All ({queue.items.length})
        </a>
        {queue.lane_counts.map((count) => (
          <a
            key={count.lane}
            href={queueHref({ lane: count.lane })}
            aria-current={filter.lane === count.lane ? 'page' : undefined}
          >
            {LANE_LABELS[count.lane]} ({count.count})
          </a>
        ))}
        <a
          href={queueHref({ disagreements: true })}
          aria-current={filter.disagreements ? 'page' : undefined}
        >
          AI and checklist disagree ({queue.items.filter(aiDisagreesWithRules).length})
        </a>
      </nav>
      {lanes.map((lane) => {
        const rows = items.filter((item) => item.lane === lane)
        // With the AI vs. rules filter, hide empty lanes; otherwise show them as empty.
        if (filter.disagreements && rows.length === 0) return null
        return (
          <section key={lane} className={`queue-lane lane-${lane}`} aria-label={LANE_LABELS[lane]}>
            <h3>
              {LANE_LABELS[lane]} <span className="muted">({rows.length})</span>
            </h3>
            {rows.length === 0 ? (
              <p className="muted">No cases in this lane.</p>
            ) : (
              <table className="queue-table">
                <thead>
                  <tr>
                    <th scope="col">Case</th>
                    <th scope="col">AI call</th>
                    <th scope="col">Summary and first step</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((item) => (
                    <QueueRow key={item.case_id} item={item} />
                  ))}
                </tbody>
              </table>
            )}
          </section>
        )
      })}
    </section>
  )
}
