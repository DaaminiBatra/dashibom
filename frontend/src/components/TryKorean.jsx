import { useState } from 'react'
import { api } from '../lib/api.js'
import { Button, ErrorNote, POLITENESS, RELATIONSHIPS, SpeakButton } from '../lib/ui.jsx'
import { MicButton, useVoice, voiceStatus } from '../lib/useVoice.jsx'

const TYPE_LABEL = { grammar: 'Grammar', particle: 'Particle', word: 'Word choice',
                     politeness: 'Politeness', meaning: 'Meaning' }

// "Try it in Korean": say or type your own Korean, get it checked and corrected.
export default function TryKorean({ initial = '' }) {
  const [korean, setKorean] = useState(initial)
  const [meaning, setMeaning] = useState('')
  const [rel, setRel] = useState('friend')
  const [input, setInput] = useState(initial ? 'voice' : 'typed')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const voice = useVoice({
    lang: 'ko', maxSeconds: 60,
    onText: (t) => { setKorean(t); setInput('voice') },
  })

  async function check(e) {
    e.preventDefault()
    setBusy(true); setError(''); setResult(null)
    try { setResult(await api.speakCheck(korean.trim(), rel, meaning.trim(), input)) }
    catch (err) { setError(err.message) }
    setBusy(false)
  }

  return (
    <div className="space-y-5">
      <form onSubmit={check} className="space-y-5">
        <div>
          <label className="font-medium" htmlFor="ko-input">Your Korean</label>
          <p className="text-sm text-stone">
            {initial ? 'That sounded like Korean, so it’s here to be checked.'
              : 'Say it with the mic or type it. Mistakes are fine; that’s the point.'}
          </p>
          <div className="relative mt-2">
            <textarea id="ko-input" value={korean} rows={3} maxLength={600}
              onChange={(e) => { setKorean(e.target.value); setInput('typed') }}
              placeholder="예: 저는 매운 음식을 좋아해요"
              className="ko w-full resize-none rounded-2xl border border-line bg-paper p-4 pr-16 text-xl" />
            <MicButton voice={voice} label="Say it in Korean" className="absolute bottom-4 right-3" />
          </div>
          {voiceStatus(voice.state) && <p className="mt-1 text-sm text-jjok" role="status">{voiceStatus(voice.state)}</p>}
          <ErrorNote error={voice.error} />
        </div>

        <label className="block">
          <span className="font-medium">What did you mean? <span className="font-normal text-stone">(optional)</span></span>
          <input value={meaning} onChange={(e) => setMeaning(e.target.value)} maxLength={300}
            placeholder="e.g. I really like spicy food"
            className="mt-2 w-full rounded-xl border border-line bg-paper px-4 py-3" />
        </label>

        <fieldset>
          <legend className="font-medium">Who are you saying it to?</legend>
          <div className="mt-3 flex flex-wrap gap-2">
            {RELATIONSHIPS.map((r) => (
              <label key={r.id}
                className={`cursor-pointer rounded-full border px-3.5 py-2 text-sm ${rel === r.id ? 'border-jjok bg-jjok text-white' : 'border-line bg-paper'}`}>
                <input type="radio" name="rel-ko" className="sr-only" checked={rel === r.id} onChange={() => setRel(r.id)} />
                {r.label}
              </label>
            ))}
          </div>
        </fieldset>

        <ErrorNote error={error} />
        <Button type="submit" className="w-full" disabled={busy || voice.state !== 'idle' || !korean.trim()}>
          {busy ? 'Checking…' : 'Check my Korean'}
        </Button>
      </form>

      {result && <CheckResult r={result} />}
    </div>
  )
}

function CheckResult({ r }) {
  return (
    <article className="reveal space-y-4 rounded-2xl bg-paper p-5 ring-1 ring-line">
      <div className="flex items-baseline justify-between">
        <span className="text-3xl font-semibold tabular-nums text-jjok">{r.score}<span className="text-base text-stone"> / 100</span></span>
        <span className={`rounded-full px-3 py-1 text-sm ${r.is_correct ? 'bg-yeondu-soft' : 'bg-bunhong-soft'}`}>
          {r.is_correct ? 'Correct' : `${r.errors.length} thing${r.errors.length === 1 ? '' : 's'} to fix`}
        </span>
      </div>
      <div>
        <p className="text-sm text-stone">A Korean listener would understand</p>
        <p>{r.understood_as}</p>
      </div>
      {!r.is_correct && r.corrected && (
        <div>
          <p className="text-sm text-stone">Corrected</p>
          <div className="flex items-start gap-1">
            <p className="ko flex-1 text-xl font-bold">{r.corrected}</p>
            <SpeakButton text={r.corrected} />
          </div>
        </div>
      )}
      {r.natural && r.natural !== r.corrected && (
        <div>
          <p className="text-sm text-stone">How a native speaker might say it</p>
          <div className="flex items-start gap-1">
            <p className="ko flex-1 text-xl">{r.natural}</p>
            <SpeakButton text={r.natural} />
          </div>
        </div>
      )}
      {r.errors.length > 0 && (
        <ul className="space-y-2">
          {r.errors.map((e, i) => (
            <li key={i} className="rounded-xl bg-hanji p-3 text-sm">
              <span className="font-medium">{TYPE_LABEL[e.type] || 'Fix'}: </span>
              <span className="ko">{e.wrong}</span> → <span className="ko font-bold">{e.fix}</span>
              {e.why && <span className="block text-stone">{e.why}</span>}
            </li>
          ))}
        </ul>
      )}
      <p className="text-sm text-stone">
        Speech level needed: {POLITENESS[r.target_politeness]}. You used: {POLITENESS[r.your_politeness] || 'unclear'}.
      </p>
      {r.praise && <p className="rounded-xl bg-yeondu-soft px-3 py-2 text-sm">{r.praise}</p>}
    </article>
  )
}
