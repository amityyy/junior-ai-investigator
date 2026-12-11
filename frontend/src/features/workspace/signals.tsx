import { useState } from 'react'

import type { AssessmentRecord } from '../../api/types'
import {
  type CaseSignal,
  cutoffText,
  fieldName,
  levelLabel,
  SIGNAL_HEADS,
  signalValue,
  WEIGHT_LABELS,
} from './labels'

type Weighting = NonNullable<AssessmentRecord['draft']>['signal_weighting'][number]

const describe = (signal: CaseSignal) => {
  const cutoff = cutoffText(signal)
  return `${fieldName(signal.field)}: ${signalValue(signal)} (${levelLabel(signal)}${cutoff ? `; ${cutoff}` : ''})`
}

/** What each cell color means, shown once above the signal columns. */
export function SignalLegend() {
  return (
    <p className="signal-legend small muted">
      Checklist reading:
      <span>
        <i className="cell level-elevated" aria-hidden="true" /> Elevated or flag set
      </span>
      <span>
        <i className="cell level-watch" aria-hidden="true" /> Watch
      </span>
      <span>
        <i className="cell level-normal" aria-hidden="true" /> Below watch
      </span>
      <span>
        <i className="cell level-context_only" aria-hidden="true" /> Context only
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

/** One queue row's signals as colored cells, so cases compare side by side at a glance. */
export function SignalStrip({ signals }: { signals: CaseSignal[] }) {
  const flagged = signals.filter((s) => s.level === 'elevated' || s.level === 'watch')
  const summary = flagged.length
    ? flagged.map((s) => `${fieldName(s.field)} ${signalValue(s)} (${levelLabel(s)})`).join(', ')
    : 'No signal at Watch or above'
  return (
    <span className="signal-strip" role="img" aria-label={summary}>
      {signals.map((signal) => (
        <span
          key={signal.field}
          className={`cell level-${signal.level}`}
          title={describe(signal)}
        />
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
            className={`signal-tile level-${signal.level}${cited.has(signal.citation_id) ? ' cited' : ''}`}
            title={signal.citation_id}
            onClick={() => onOpen(signal.citation_id)}
          >
            <span className="signal-tile-name">{fieldName(signal.field)}</span>
            <strong>{signalValue(signal)}</strong>
            <span className="signal-tile-level">
              {levelLabel(signal)}
              {cited.has(signal.citation_id) && ' · cited'}
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}

/** A signal is worth a row by default if the checklist flags it, it is missing, or the AI
 *  leaned on it. Quiet signals fold away behind one toggle. */
function notable(signal: CaseSignal, weight: Weighting | undefined) {
  return (
    signal.level === 'elevated' ||
    signal.level === 'watch' ||
    signal.level === 'unknown' ||
    weight?.weight === 'drives_call' ||
    weight?.weight === 'supports'
  )
}

/** The case's signals beside the AI's weighting of each: what the data says, what the checklist
 *  makes of it, and how the AI used it. A row opens the AI's reason and the source. */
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
  const shown = showAll ? signals : signals.filter((s) => notable(s, weights.get(s.field)))
  const hidden = signals.length - shown.length

  return (
    <div className="signal-rows">
      <div className="signal-row-head" aria-hidden="true">
        <span>Signal</span>
        <span>Value</span>
        <span>Checklist</span>
        <span>AI weighed it as</span>
      </div>
      {shown.length === 0 && (
        <p className="muted small">
          No signal reaches a checklist cutoff, and the AI did not rely on any as a concern.
        </p>
      )}
      <ul>
        {shown.map((signal) => {
          const weight = weights.get(signal.field)
          const cutoff = cutoffText(signal)
          return (
            <li key={signal.field} className={`signal-row level-${signal.level}`}>
              <details>
                <summary>
                  <span className="signal-name">
                    <i className={`cell level-${signal.level}`} aria-hidden="true" />
                    {fieldName(signal.field)}
                  </span>
                  <span className="signal-value">{signalValue(signal)}</span>
                  <span className="signal-level">{levelLabel(signal)}</span>
                  <span>
                    {weight ? (
                      <span className={`badge weight-${weight.weight}`}>
                        {WEIGHT_LABELS[weight.weight]}
                      </span>
                    ) : (
                      <span className="muted small">Not weighed</span>
                    )}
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
                    {cutoff ? `Checklist cutoffs for this care setting: ${cutoff}.` : null}
                    {signal.level === 'context_only' &&
                      'The checklist shows this for context and never scores it here.'}
                    {signal.level === 'unknown' &&
                      'The checklist cannot use this value; a missing value is never read as 0.'}{' '}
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
          Show {hidden} quieter signal{hidden === 1 ? '' : 's'}
        </button>
      )}
    </div>
  )
}
