import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../lib/api.js'
import { Button, ErrorNote, SpeakButton } from '../lib/ui.jsx'

export default function RustCheck({ onDone }) {
  const [sid, setSid] = useState(null)
  const [item, setItem] = useState(null)
  const [count, setCount] = useState({ n: 0, max: 30 })
  const [feedback, setFeedback] = useState(null)
  const [pending, setPending] = useState(null)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [started, setStarted] = useState(false)
  const navigate = useNavigate()

  async function start() {
    setStarted(true); setError('')
    try {
      const r = await api.rustStart()
      setSid(r.session_id); setItem(r.item); setCount({ n: 0, max: r.max_items })
    } catch (e) { setError(e.message); setStarted(false) }
  }

  async function answer(choice) {
    setError('')
    try {
      const r = await api.rustAnswer(sid, item.id, choice)
      setFeedback({ ...r.feedback, choice })
      setPending(r)
    } catch (e) { setError(e.message) }
  }

  function next() {
    const r = pending
    setFeedback(null); setPending(null)
    if (r.done) { setResult(r); onDone?.() }
    else { setItem(r.item); setCount({ n: r.n_answered, max: r.max_items }) }
  }

  useEffect(() => {
    if (!feedback) return
    const t = setTimeout(next, feedback.correct ? 700 : 1600)
    return () => clearTimeout(t)
  }, [feedback]) // eslint-disable-line react-hooks/exhaustive-deps

  if (result) return <RustResult result={result} onContinue={() => navigate('/')} />

  if (!started) {
    return (
      <section className="space-y-6 pt-6">
        <h1 className="ko text-4xl font-bold text-jjok">실력 점검</h1>
        <p className="text-lg leading-relaxed">
          The rust check: about 20 to 30 quick questions to find out what you still remember.
          It adapts as you go, so it gets easier or harder depending on your answers.
        </p>
        <p className="text-stone">
          Tap <em>I don’t know</em> instead of guessing. Honest answers make your review plan better.
        </p>
        <ErrorNote error={error} />
        <Button className="w-full" onClick={start}>Start the rust check</Button>
      </section>
    )
  }
  if (!item) return <p className="pt-10 text-center text-stone">Loading…</p>

  const pct = Math.min(100, (count.n / count.max) * 100)
  return (
    <section className="pt-2">
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-line" role="progressbar"
        aria-valuenow={count.n} aria-valuemax={count.max} aria-label="Rust check progress">
        <div className="h-full bg-yeondu transition-all" style={{ width: `${pct}%` }} />
      </div>
      <p className="mt-2 text-sm text-stone">Question {count.n + 1}, up to {count.max}</p>

      <div className="mt-10 text-center">
        <p className="text-sm text-stone">{item.kind === 'grammar' ? 'What does this pattern mean?' : 'What does this mean?'}</p>
        <div className="mt-3 flex items-center justify-center gap-1">
          <span className="ko text-5xl font-bold text-meok">{item.korean}</span>
          {item.kind === 'vocab' && <SpeakButton text={item.korean} />}
        </div>
      </div>

      <div className="mt-10 grid gap-2">
        {item.options.map((o) => {
          let tone = 'border-line bg-paper'
          if (feedback) {
            if (o === feedback.answer) tone = 'border-yeondu bg-yeondu-soft'
            else if (o === feedback.choice) tone = 'border-bunhong bg-bunhong-soft'
          }
          return (
            <button key={o} disabled={!!feedback} onClick={() => answer(o)}
              className={`min-h-12 rounded-xl border px-4 py-3 text-left ${tone}`}>
              {o}
            </button>
          )
        })}
        <button disabled={!!feedback} onClick={() => answer(null)}
          className="mt-2 py-3 text-jjok">I don’t know</button>
      </div>
      <ErrorNote error={error} />
    </section>
  )
}

export function RustResult({ result, onContinue }) {
  const levels = Object.values(result.result.by_level)
  return (
    <section className="space-y-6 pt-6">
      <h1 className="ko text-4xl font-bold text-jjok">다시 봄</h1>
      <p className="text-lg">Here’s roughly how much of each book is still with you.</p>
      <BookBars levels={levels} />
      <p className="text-stone">
        Missed words come back first. Words you still know are spread over the next week,
        so reviews stay short. {result.cards_created} cards are ready.
      </p>
      <Button className="w-full" onClick={onContinue}>Go to today</Button>
    </section>
  )
}

export function BookBars({ levels }) {
  return (
    <ul className="space-y-3">
      {levels.filter((l) => l.name !== 'Intermediate').map((l) => (
        <li key={l.name}>
          <div className="flex justify-between text-sm">
            <span>{l.name}</span>
            <span className="tabular-nums text-stone">{Math.round(l.estimated_retained * 100)}%</span>
          </div>
          <div className="mt-1 h-2.5 overflow-hidden rounded-full bg-bunhong-soft">
            <div className="h-full rounded-full bg-jjok" style={{ width: `${l.estimated_retained * 100}%` }} />
          </div>
        </li>
      ))}
    </ul>
  )
}
