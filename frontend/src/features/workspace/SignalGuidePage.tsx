import { useState, type FormEvent } from 'react'

import type { ApiClient } from '../../api/client'
import type { ApiRequestError } from '../../api/errors'
import type { SignalGuide, SignalGuideNote } from '../../api/types'
import { formatUtc } from '../runtime/runtimeLabels'
import { ErrorNotice } from './ErrorNotice'
import { fieldName, formatValue } from './labels'
import { toApiRequestError, useResource } from './useResource'
import { WriteError } from './WriteError'

type GuideSignal = SignalGuide['draft']['signals'][number]
type Role = GuideSignal['role']

const ROLES: { role: Role; title: string; hint: string }[] = [
  { role: 'primary', title: 'Primary', hint: 'Can drive a call, alone or with one other signal.' },
  {
    role: 'supporting',
    title: 'Supporting',
    hint: 'Adds weight to a concern another signal raises.',
  },
  { role: 'context_only', title: 'Context only', hint: 'Explains other signals; never raises priority alone.' },
]

const SETTINGS: Record<string, string> = {
  adult_day: 'Adult day',
  in_home: 'In-home',
  residential: 'Residential',
}

function SignalCard({ entry, notes }: { entry: GuideSignal; notes: SignalGuideNote[] }) {
  return (
    <li className="guide-signal">
      <details>
        <summary>
          <strong>{fieldName(entry.signal)}</strong>
          <span className="muted"> — {entry.why}</span>
        </summary>
        <dl>
          <dt>Where it matters</dt>
          <dd>{entry.where_it_matters}</dd>
          <dt>Innocent explanations</dt>
          <dd>{entry.innocent_explanations}</dd>
          <dt>More concerning when</dt>
          <dd>{entry.more_concerning_when}</dd>
          {entry.overlaps_with.length > 0 && (
            <>
              <dt>Counted once with</dt>
              <dd>{entry.overlaps_with.map(fieldName).join(', ')}</dd>
            </>
          )}
        </dl>
        {notes.length > 0 && (
          <ul className="guide-notes">
            {notes.map((note) => (
              <li key={note.note_number}>
                <span className="badge">Investigator's view</span> {note.text}
              </li>
            ))}
          </ul>
        )}
      </details>
    </li>
  )
}

/** The code-computed facts the AI read, folded away: how each number spreads per care setting. */
function Facts({ guide }: { guide: SignalGuide }) {
  const { facts } = guide
  const strongest = [...facts.pairs]
    .sort((a, b) => Math.abs(b.correlation) - Math.abs(a.correlation))
    .slice(0, 6)
  return (
    <details className="guide-facts">
      <summary>Facts the AI read (computed in code from the {facts.case_count} referrals)</summary>
      <p className="muted small">
        Referred cases only, with no confirmed outcomes: these describe the queue, not what fraud
        looks like. {facts.both_integrity_flags} cases set both billing-integrity flags,{' '}
        {facts.all_four_flags} set all four flags and {facts.no_flags} set none.
      </p>
      <table className="guide-table">
        <thead>
          <tr>
            <th scope="col">Signal</th>
            <th scope="col">Care setting</th>
            <th scope="col">Cases</th>
            <th scope="col">Median</th>
            <th scope="col">Middle half</th>
            <th scope="col">Range</th>
          </tr>
        </thead>
        <tbody>
          {facts.spreads
            .filter((spread) => spread.case_count > 0)
            .map((spread) => {
              const show = (value: number | null) =>
                value === null ? '—' : formatValue(spread.signal, value)
              return (
                <tr key={`${spread.signal}:${spread.care_setting}`}>
                  <td>{fieldName(spread.signal)}</td>
                  <td>{SETTINGS[spread.care_setting] ?? spread.care_setting}</td>
                  <td>{spread.case_count}</td>
                  <td>{show(spread.median)}</td>
                  <td>
                    {show(spread.lower_quartile)} to {show(spread.upper_quartile)}
                  </td>
                  <td>
                    {show(spread.minimum)} to {show(spread.maximum)}
                  </td>
                </tr>
              )
            })}
        </tbody>
      </table>
      <p className="small">
        <strong>Move together most:</strong>{' '}
        {strongest
          .map((pair) => `${fieldName(pair.first)} and ${fieldName(pair.second)} (${pair.correlation})`)
          .join('; ')}
        .
      </p>
    </details>
  )
}

function NoteForm({
  client,
  guide,
  onSaved,
}: {
  client: ApiClient
  guide: SignalGuide
  onSaved: () => void
}) {
  const [signal, setSignal] = useState('')
  const [text, setText] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<ApiRequestError | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setSaving(true)
    setError(null)
    try {
      await client.addSignalGuideNote({
        guide_id: guide.guide_id,
        signal: signal || null,
        text,
      })
      setText('')
      onSaved()
    } catch (caught) {
      setError(toApiRequestError(caught))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form className="guide-note-form" onSubmit={submit} aria-labelledby="guide-note-title">
      <h3 id="guide-note-title">Disagree or add context</h3>
      <p className="muted small">
        Your note is your judgment, not evidence. It changes nothing now; the AI reads every note
        before it writes the next guide.
      </p>
      <label className="field">
        Signal
        <select value={signal} onChange={(event) => setSignal(event.target.value)}>
          <option value="">The guide as a whole</option>
          {guide.draft.signals.map((entry) => (
            <option key={entry.signal} value={entry.signal}>
              {fieldName(entry.signal)}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        Note
        <textarea value={text} onChange={(event) => setText(event.target.value)} rows={2} />
      </label>
      <div className="actions">
        <button type="submit" disabled={saving || text.trim().length < 3}>
          {saving ? 'Saving…' : 'Save note'}
        </button>
      </div>
      {error && <WriteError error={error} onRefresh={onSaved} />}
    </form>
  )
}

/** How the AI decided which signals matter for this queue, before it assessed any case. */
export function SignalGuidePage({ client }: { client: ApiClient }) {
  const { resource, reload } = useResource((signal) => client.getSignalGuide(signal), 'guide')
  if (resource.status === 'loading') return <p role="status">Loading the signal guide…</p>
  if (resource.status === 'error') {
    return <ErrorNotice error={resource.error} title="Cannot load the signal guide" onRetry={reload} />
  }
  const { guide, notes } = resource.data
  if (!guide) {
    return (
      <section className="panel" aria-labelledby="guide-title">
        <h2 id="guide-title">Signal guide</h2>
        <p className="notice tone-warning">
          This batch has no signal guide. Assessments made with `assess` write one first.
        </p>
      </section>
    )
  }
  const notesFor = (signal: string | null) => notes.filter((note) => note.signal === signal)

  return (
    <section className="panel guide" aria-labelledby="guide-title">
      <h2 id="guide-title">Signal guide</h2>
      <p className="muted">
        Before assessing any case, the AI read facts about this queue and decided which signals
        matter, which overlap, and what innocently explains each. Every case assessment read this
        guide. There are no fixed cutoffs: each case compares its values with cases of the same care
        setting.
      </p>
      <p className="muted small">
        Written by {guide.model} {formatUtc(guide.generated_at)} · {guide.notes_considered}{' '}
        investigator note{guide.notes_considered === 1 ? '' : 's'} read · checked in code (every
        signal covered, numbers only from the facts) · <code>{guide.guide_id}</code>
      </p>
      <p className="guide-overview">{guide.draft.overview}</p>

      {ROLES.map(({ role, title, hint }) => {
        const entries = guide.draft.signals.filter((entry) => entry.role === role)
        if (entries.length === 0) return null
        return (
          <section key={role} className={`guide-role role-${role}`} aria-label={title}>
            <h3>
              {title} <span className="muted small">{hint}</span>
            </h3>
            <ul>
              {entries.map((entry) => (
                <SignalCard key={entry.signal} entry={entry} notes={notesFor(entry.signal)} />
              ))}
            </ul>
          </section>
        )
      })}

      <h3>How signals combine</h3>
      <ul className="guide-combinations">
        {guide.draft.combinations.map((combination) => (
          <li key={combination.signals.join('+')}>
            <strong>{combination.signals.map(fieldName).join(' + ')}:</strong> {combination.reading}
          </li>
        ))}
      </ul>

      <Facts guide={guide} />

      {notesFor(null).length > 0 && (
        <>
          <h3>Investigator notes on the whole guide</h3>
          <ul className="guide-notes">
            {notesFor(null).map((note) => (
              <li key={note.note_number}>{note.text}</li>
            ))}
          </ul>
        </>
      )}
      <NoteForm client={client} guide={guide} onSaved={reload} />
    </section>
  )
}
