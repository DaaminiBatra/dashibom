import { useState } from 'react'
import { POLITENESS, SpeakButton, toWhom } from '../lib/ui.jsx'

// A suggested lesson made from one captured moment.
export default function LessonCard({ moment, onDecide, onRetry, busy }) {
  const [showTrace, setShowTrace] = useState(false)
  const L = moment.lesson || {}
  const parts = Array.isArray(L.parts) ? L.parts : []
  const newWords = Array.isArray(L.new_words) ? L.new_words : []
  if (!moment.lesson && moment.status === 'pending') {
    return (
      <article className="rounded-2xl bg-paper p-5 ring-1 ring-line" aria-busy="true">
        <p className="text-sm text-stone">You said to {toWhom(moment.relationship)}: “{moment.text}”</p>
        <p className="mt-3 flex items-center gap-2 text-jjok" role="status">
          <span className="size-2 animate-pulse rounded-full bg-yeondu" />
          Making it Korean and checking it…
        </p>
      </article>
    )
  }
  if (moment.status === 'failed') {
    return (
      <article className="rounded-2xl bg-paper p-5 ring-1 ring-line">
        <p className="text-stone">“{moment.text}”</p>
        <p className="mt-2 text-sm">The tutor couldn’t make this one into Korean yet.</p>
        {typeof L.error === 'string' && <p className="mt-1 text-xs text-stone">Reason: {L.error.slice(0, 160)}</p>}
        <div className="mt-4 flex gap-2">
          {onRetry && (
            <button disabled={busy} onClick={() => onRetry(moment.id)}
              className="min-h-11 flex-1 rounded-xl bg-jjok font-medium text-white disabled:opacity-50">
              Try again
            </button>
          )}
          {onDecide && (
            <button disabled={busy} onClick={() => onDecide(moment.id, false)}
              className="min-h-11 rounded-xl px-4 text-stone hover:bg-hanji disabled:opacity-50">
              Remove
            </button>
          )}
        </div>
      </article>
    )
  }
  const trace = L.agent_trace || []
  return (
    <article className="rounded-2xl bg-paper p-5 ring-1 ring-line">
      <p className="text-sm text-stone">
        You said to {toWhom(moment.relationship)}: “{moment.text}”
      </p>
      <div className="mt-3 flex items-start gap-1">
        <p className="ko flex-1 text-2xl font-bold leading-snug text-meok">{L.korean}</p>
        <SpeakButton text={L.korean} />
      </div>
      <p className="text-sm text-stone">{L.romanization}</p>
      <p className="mt-2">{L.meaning}</p>

      {parts.length > 0 && (
        <ul className="mt-4 flex flex-wrap gap-2">
          {parts.map((p, i) => (
            <li key={i} className="rounded-lg bg-hanji px-2.5 py-1.5 text-sm">
              <span className="ko font-bold">{p.korean}</span>
              <span className="text-stone"> {p.meaning}</span>
            </li>
          ))}
        </ul>
      )}
      {L.mnemonic && <p className="mt-4 rounded-xl bg-yeondu-soft px-3 py-2 text-sm">{L.mnemonic}</p>}
      <p className="mt-3 text-sm text-stone">
        {POLITENESS[L.politeness] || L.politeness}
        {newWords.length ? `, new: ${newWords.join(', ')}` : ', no new words'}
      </p>
      {L.dictionary && Object.keys(L.dictionary).length > 0 && (
        <ul className="mt-2 space-y-1 text-sm">
          {Object.entries(L.dictionary).map(([w, d]) => (
            <li key={w}>
              <span className="ko font-medium">{w}</span>
              <span className="text-stone">
                {d.found ? ` · in the learners’ dictionary${d.meanings?.length ? `: ${d.matched ? d.meanings[0] : d.meanings.slice(0, 2).join('; ')}` : ''}`
                  : ' · not found in the learners’ dictionary'}
              </span>
            </li>
          ))}
        </ul>
      )}

      {trace.length > 1 && (
        <div className="mt-3">
          <button className="text-sm text-jjok underline" onClick={() => setShowTrace(!showTrace)}>
            {showTrace ? 'Hide how the tutor checked this' : `The tutor revised this ${trace.length - 1} time${trace.length > 2 ? 's' : ''}`}
          </button>
          {showTrace && (
            <ol className="mt-2 space-y-2 text-sm">
              {trace.map((t) => (
                <li key={t.step} className={`rounded-lg p-2 ${t.step === (L.chosen_step ?? trace.length - 1) ? 'bg-yeondu-soft' : 'bg-hanji'}`}>
                  <span className="ko">{t.korean}</span>
                  {t.step === (L.chosen_step ?? trace.length - 1) && <span className="ml-2 text-xs text-jjok">chosen</span>}
                  <span className="block text-stone">
                    {t.problems.length ? t.problems.join(' ') : 'Passed all checks.'}
                  </span>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}

      {onDecide && (
        <div className="mt-5 flex gap-2">
          <button disabled={busy} onClick={() => onDecide(moment.id, true)}
            className="min-h-11 flex-1 rounded-xl bg-jjok font-medium text-white disabled:opacity-50">
            Add to my cards
          </button>
          <button disabled={busy} onClick={() => onDecide(moment.id, false)}
            className="min-h-11 rounded-xl px-4 text-stone hover:bg-hanji disabled:opacity-50">
            Skip
          </button>
        </div>
      )}
    </article>
  )
}
