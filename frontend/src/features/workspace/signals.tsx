import { useState } from 'react'

import type { AssessmentRecord } from '../../api/types'
import {
  type CaseSignal,
  cellClass,
  fieldName,
  positionText,
  SIGNAL_HEADS,
  signalValue,
  USE_LABELS,
} from './labels'

type Weighting = NonNullable<AssessmentRecord['draft']>['signal_weighting'][number]

const describe = (signal: CaseSignal) =>
  `${fieldName(signal.field)}: ${signalValue(signal)} (${USE_LABELS[signal.ai_use]}; ${positionText(signal)})`

/** What each cell color means, shown once above the signal columns. */
export function SignalLegend() {
  return (
    <p className="signal-legend small muted">
      How the AI used each signal:
      <span>
        <i className="cell level-elevated" aria-hidden="true" /> Drives the call
      </span>
      <span>
        <i className="cell level-watch" aria-hidden="true" /> Supports
      </span>
      <span>
        <i className="cell level-context_only" aria-hidden="true" /> Discounted
      </span>
      <span>
        <i className="cell level-normal" aria-hidden="true" /> Not weighed
      </span>
      <span>
        <i className="cell level-unknown" aria-hidden="true" /> Missing or invalid
      </span>
    </p>
  )
}

/** Column heads for the side-by-side signal view, in the order every row uses. */
export function SignalHeads({ signals }: { signals: CaseSignal[] }) {
  return (
    <span className="signal-heads" aria-hidden="true">
      {signals.map((signal) => (
        <span key={signal.field}>{SIGNAL_HEADS[signal.field] ?? signal.field}</span>
      ))}
    </span>
  )
}

const relied = (s: CaseSignal) => s.ai_use === 'drives_call' || s.ai_use === 'supports'

/** One queue row's signals as colored cells, so cases compare side by side at a glance. */
export function SignalStrip({ signals }: { signals: CaseSignal[] }) {
  const used = signals.filter(relied)
  const summary = used.length
    ? used.map((s) => `${fieldName(s.field)} ${signalValue(s)} (${USE_LABELS[s.ai_use]})`).join(', ')
    : 'The AI relied on no signal as a concern'
  return (
    <span className="signal-strip" role="img" aria-label={summary}>
      {signals.map((signal) => (
        <span key={signal.field} className={`cell ${cellClass(signal)}`} title={describe(signal)} />
      ))}
    </span>
  )
}

/** Every signal with its value, for checking a case before closing it. Each opens its source;
 *  `cited` marks the ones the AI's reasoning relied on. */
export function SignalGrid({
  signals,
  cited = new Set<string>(),
  onOpen,
}: {
  signals: CaseSignal[]
  cited?: ReadonlySet<string>
  onOpen: (citationId: string) => void
}) {
  return (
    <ul className="signal-grid">
      {signals.map((signal) => (
        <li key={signal.field}>
          <button
            type="button"
            className={`signal-tile ${cellClass(signal)}${cited.has(signal.citation_id) ? ' cited' : ''}`}
            title={`${signal.citation_id} · ${positionText(signal)}`}
            onClick={() => onOpen(signal.citation_id)}
          >
            <span className="signal-tile-name">{fieldName(signal.field)}</span>
            <strong>{signalValue(signal)}</strong>
            <span className="signal-tile-level">
              {USE_LABELS[signal.ai_use]}
              {cited.has(signal.citation_id) && ' · cited'}
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}

/** A signal gets a row by default if the AI relied on it or its value is missing. Quiet signals
 *  fold away behind one toggle. */
const notable = (signal: CaseSignal) => relied(signal) || signal.value_status !== 'present'

const USE_ORDER: Record<CaseSignal['ai_use'], number> = {
  drives_call: 0,
  supports: 1,
  discounted: 2,
  not_weighed: 3,
}

/** The case's signals: the value, where it sits among same-setting cases, and how the AI used
 *  it, strongest use first. A row opens the AI's reason and the source. */
export function SignalRows({
  signals,
  weighting,
  onOpen,
}: {
  signals: CaseSignal[]
  weighting: Weighting[]
  onOpen: (citationId: string) => void
}) {
  const [showAll, setShowAll] = useState(false)
  const weights = new Map(weighting.map((w) => [w.signal, w]))
  const ordered = [...signals].sort((a, b) => USE_ORDER[a.ai_use] - USE_ORDER[b.ai_use])
  const shown = showAll ? ordered : ordered.filter(notable)
  const hidden = signals.length - shown.length

  return (
    <div className="signal-rows">
      <div className="signal-row-head" aria-hidden="true">
        <span>Signal</span>
        <span>Value</span>
        <span>Compared with similar cases</span>
        <span>AI used it as</span>
      </div>
      {shown.length === 0 && (
        <p className="muted small">The AI relied on no signal as a concern.</p>
      )}
      <ul>
        {shown.map((signal) => {
          const weight = weights.get(signal.field)
          return (
            <li key={signal.field} className={`signal-row ${cellClass(signal)}`}>
              <details>
                <summary>
                  <span className="signal-name">
                    <i className={`cell ${cellClass(signal)}`} aria-hidden="true" />
                    {fieldName(signal.field)}
                  </span>
                  <span className="signal-value">{signalValue(signal)}</span>
                  <span className="signal-level">{positionText(signal)}</span>
                  <span>
                    <span className={`badge weight-${signal.ai_use}`}>
                      {USE_LABELS[signal.ai_use]}
                    </span>
                  </span>
                </summary>
                <div className="signal-why">
                  {weight ? (
                    <p>
                      <span className="muted">AI: </span>
                      {weight.reason}
                    </p>
                  ) : (
                    <p className="muted">The AI did not weigh this signal.</p>
                  )}
                  <p className="muted small">
                    {signal.value_status !== 'present' &&
                      'A missing or invalid value is never read as 0. '}
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => onOpen(signal.citation_id)}
                    >
                      Open the source
                    </button>
                  </p>
                </div>
              </details>
            </li>
          )
        })}
      </ul>
      {hidden > 0 && (
        <button type="button" className="link-button small" onClick={() => setShowAll(true)}>
          Show {hidden} more signal{hidden === 1 ? '' : 's'} (discounted or not weighed)
        </button>
      )}
    </div>
  )
}
