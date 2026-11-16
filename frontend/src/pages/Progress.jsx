import { useEffect, useState } from 'react'
import { api } from '../lib/api.js'
import { ErrorNote } from '../lib/ui.jsx'
import { BookBars } from './RustCheck.jsx'

const pct = (x) => (x == null ? '–' : `${Math.round(x * 100)}%`)

function Compare({ title, explain, rows }) {
  return (
    <section className="rounded-2xl bg-paper p-5 ring-1 ring-line">
      <h2 className="font-semibold">{title}</h2>
      <p className="mt-1 text-sm text-stone">{explain}</p>
      <ul className="mt-4 space-y-3">
        {rows.map((r) => (
          <li key={r.label}>
            <div className="flex justify-between text-sm">
              <span>{r.label}</span>
              <span className="tabular-nums text-stone">{r.display ?? pct(r.value)}{r.n != null ? ` (${r.n})` : ''}</span>
            </div>
            <div className="mt-1 h-2.5 overflow-hidden rounded-full bg-hanji">
              <div className={`h-full rounded-full ${r.color}`} style={{ width: `${(r.value ?? 0) * 100}%` }} />
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

export default function Progress() {
  const [s, setS] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => { api.stats().then(setS).catch((e) => setError(e.message)) }, [])
  if (error) return <ErrorNote error={error} />
  if (!s) return <p className="pt-10 text-center text-stone">Loading…</p>

  const src = s.retention_by_source
  const rv = s.retention_rusty_vs_new
  const mm = s.memory_model
  const nd = s.nudges.response_rate_by_policy

  return (
    <div className="space-y-5">
      <header>
        <h1 className="ko text-3xl font-bold text-jjok">성장</h1>
        <p className="text-stone">
          {s.cards.total} cards, {s.reviews} reviews.
          {s.sample && ' These are sample numbers for the demo.'}
        </p>
      </header>

      <Compare
        title="Do words from your own day stick better?"
        explain="Recall rate on reviews a day or more after the last one."
        rows={[
          { label: 'From your day', value: src.life.recall_rate, n: src.life.n, color: 'bg-jjok' },
          { label: 'From the textbooks', value: src.textbook.recall_rate, n: src.textbook.n, color: 'bg-stone' },
        ]}
      />

      <Compare
        title="Coming back vs brand new"
        explain="Words you knew before your break should return faster."
        rows={[
          { label: 'Coming back', value: rv.rusty.recall_rate, n: rv.rusty.n, color: 'bg-bunhong' },
          { label: 'Brand new', value: rv.new.recall_rate, n: rv.new.n, color: 'bg-yeondu' },
        ]}
      />

      <section className="rounded-2xl bg-paper p-5 ring-1 ring-line">
        <h2 className="font-semibold">Memory model</h2>
        {mm.status === 'ok' ? (
          <>
            <p className="mt-1 text-sm text-stone">
              How well each model predicted your later reviews. Lower log loss and higher AUC are better.
            </p>
            <table className="mt-3 w-full text-sm tabular-nums">
              <thead className="text-left text-stone">
                <tr><th className="font-normal">Model</th><th className="font-normal">Log loss</th><th className="font-normal">AUC</th></tr>
              </thead>
              <tbody>
                <tr><td>Standard (FSRS)</td><td>{mm.fsrs.log_loss.toFixed(3)}</td><td>{mm.fsrs.auc?.toFixed(2) ?? '–'}</td></tr>
                <tr className="font-medium text-jjok"><td>Dashibom</td><td>{mm.dashibom.log_loss.toFixed(3)}</td><td>{mm.dashibom.auc?.toFixed(2) ?? '–'}</td></tr>
              </tbody>
            </table>
          </>
        ) : (
          <p className="mt-1 text-sm text-stone">
            Needs {mm.needed} reviews to train; you have {mm.n_reviews}. Keep reviewing and this fills in.
          </p>
        )}
      </section>

      <Compare
        title="The tutor checking its own work"
        explain="Lessons whose Korean passed the politeness and new-word checks."
        rows={[
          { label: 'First draft', value: s.agent.lessons ? s.agent.first_draft_passed / s.agent.lessons : null,
            n: s.agent.lessons, color: 'bg-stone' },
          { label: 'After revising', value: s.agent.lessons ? s.agent.passed_after_agent / s.agent.lessons : null,
            n: s.agent.lessons, color: 'bg-jjok' },
        ]}
      />

      <Compare
        title="When reminders work"
        explain="Reminders opened within an hour. Learned timing vs a fixed 9am, 1pm, 7pm schedule, on alternate days."
        rows={[
          { label: 'Learned timing', value: nd.bandit.recall_rate, n: nd.bandit.n, color: 'bg-jjok' },
          { label: 'Fixed schedule', value: nd.fixed.recall_rate, n: nd.fixed.n, color: 'bg-stone' },
        ]}
      />

      {s.speaking?.available && (s.speaking.say.n > 0 || s.speaking.free.n > 0) && (
        <Compare
          title="Speaking"
          explain="Average score of your first 10 tries vs your latest 10."
          rows={[
            { label: 'Say it back, first tries', value: s.speaking.say.first_avg != null ? s.speaking.say.first_avg / 100 : null, n: s.speaking.say.n, color: 'bg-stone' },
            { label: 'Say it back, recent', value: s.speaking.say.recent_avg != null ? s.speaking.say.recent_avg / 100 : null, color: 'bg-jjok' },
            { label: 'Your own Korean, first tries', value: s.speaking.free.first_avg != null ? s.speaking.free.first_avg / 100 : null, n: s.speaking.free.n, color: 'bg-stone' },
            { label: 'Your own Korean, recent', value: s.speaking.free.recent_avg != null ? s.speaking.free.recent_avg / 100 : null, color: 'bg-jjok' },
          ]}
        />
      )}

      {s.rust_check && (
        <section className="rounded-2xl bg-paper p-5 ring-1 ring-line">
          <h2 className="mb-4 font-semibold">Rust check</h2>
          <BookBars levels={Object.values(s.rust_check.by_level)} />
        </section>
      )}
    </div>
  )
}
