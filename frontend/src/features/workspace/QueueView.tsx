import type { Lane, QueueItem, QueueResponse } from '../../api/types'
import {
  aiDisagreesWithRules,
  callLabel,
  formatCents,
  HOLD_LABELS,
  LANE_LABELS,
  LANE_ORDER,
  RISK_LABELS,
  STATUS_LABELS,
} from './labels'
import { caseHref, laneHref, queueHref, quickReviewHref, type QueueFilter } from './routing'
import { SignalHeads, SignalLegend, SignalStrip } from './signals'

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
      <td className="amount">
        {item.claim_amount_cents === null ? (
          <span className="muted">—</span>
        ) : (
          formatCents(item.claim_amount_cents)
        )}
      </td>
      <td>
        <strong className="call-text">{callLabel(assessment)}</strong>
        <div className="risk-line">
          <span className={`risk-pill risk-${assessment.risk_level}`}>
            Risk {RISK_LABELS[assessment.risk_level]}
          </span>
          {aiDisagreesWithRules(item) && (
            <span className="badge tone-warning">
              Checklist says {RISK_LABELS[item.rule_baseline_risk]}
            </span>
          )}
        </div>
      </td>
      <td>
        <SignalStrip signals={item.signals} />
      </td>
      <td>
        {/* Two lines in the row; the whole takeaway is on hover and on the case page. */}
        <div className="clamp-2" title={assessment.takeaway}>
          {assessment.takeaway}
        </div>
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

/** The Quick review lane in place of its rows: those cases are worked one at a time on their
 *  own page. Every case is still one click away in the folded list. */
function QuickReviewSummary({ items }: { items: QueueItem[] }) {
  const waiting = items.filter((item) => item.review_status === 'not_started').length
  return (
    <section className="queue-lane lane-quick_review quick-summary" aria-label={LANE_LABELS.quick_review}>
      <h3>
        {LANE_LABELS.quick_review} <span className="muted">({items.length})</span>
      </h3>
      <p>
        Low risk, likely false positives with no safety hold, where the AI and the rule checklist
        agree. They are checked one at a time in Quick review, so they are not listed here.{' '}
        {waiting} waiting
        {items.length > waiting && `, ${items.length - waiting} decided`}.
      </p>
      <a className="button primary" href={quickReviewHref()}>
        Open Quick review →
      </a>
      <details>
        <summary>List all {items.length}</summary>
        <ul className="quick-list">
          {items.map((item) => (
            <li key={item.case_id}>
              <a className="case-id" href={caseHref(item.case_id)}>
                {item.case_id}
              </a>{' '}
              <span className="muted small">{item.care_type}</span>{' '}
              <span className={`badge status-${item.review_status}`}>
                {STATUS_LABELS[item.review_status]}
              </span>
            </li>
          ))}
        </ul>
      </details>
      <p className="muted small">
        If a case there is not low risk, "Not low risk: move to the queue" puts it in Verify next
        with the full case view.
      </p>
    </section>
  )
}

// The queue lists the cases that need a full look; Quick review has its own page.
const QUEUE_LANES: readonly Lane[] = ['priority_review', 'verify_next']

/** The prepared queue by lane. The AI vs. rules filter lists every lane, Quick review included. */
export function QueueView({ queue, filter }: { queue: QueueResponse; filter: QueueFilter }) {
  const items = queue.items.filter(
    (item) =>
      (!filter.lane || item.lane === filter.lane) &&
      (!filter.disagreements || aiDisagreesWithRules(item)),
  )
  const lanes = filter.disagreements
    ? LANE_ORDER
    : filter.lane
      ? QUEUE_LANES.filter((lane) => lane === filter.lane)
      : QUEUE_LANES
  const quick = queue.items.filter((item) => item.lane === 'quick_review')
  const showQuick = !filter.disagreements && (!filter.lane || filter.lane === 'quick_review')
  const inQueue = queue.items.filter((item) => item.lane !== 'quick_review').length
  // Every row lists the same signals in the same order, so one set of heads fits all.
  const heads = queue.items[0]?.signals ?? []

  return (
    <section className="panel queue" aria-labelledby="queue-title">
      <h2 id="queue-title">Queue</h2>
      <nav className="filters" aria-label="Queue filters">
        <a href={queueHref()} aria-current={!filter.lane && !filter.disagreements ? 'page' : undefined}>
          Needs a full look ({inQueue})
        </a>
        {queue.lane_counts.map((count) => (
          <a
            key={count.lane}
            href={laneHref(count.lane)}
            aria-current={filter.lane === count.lane ? 'page' : undefined}
          >
            {LANE_LABELS[count.lane]} ({count.count}){count.lane === 'quick_review' && ' →'}
          </a>
        ))}
        <a
          href={queueHref({ disagreements: true })}
          aria-current={filter.disagreements ? 'page' : undefined}
        >
          AI and checklist disagree ({queue.items.filter(aiDisagreesWithRules).length})
        </a>
      </nav>
      {lanes.length > 0 && <SignalLegend />}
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
                    <th scope="col">Amount</th>
                    <th scope="col">AI call</th>
                    <th scope="col">
                      <span className="visually-hidden">Signals</span>
                      <SignalHeads signals={heads} />
                    </th>
                    <th scope="col">Summary</th>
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
      {showQuick && <QuickReviewSummary items={quick} />}
    </section>
  )
}
