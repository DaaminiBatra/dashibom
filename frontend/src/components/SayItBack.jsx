import { useState } from 'react'
import { api } from '../lib/api.js'
import { ErrorNote } from '../lib/ui.jsx'
import { MicButton, useVoice, voiceStatus } from '../lib/useVoice.jsx'

// "Say it back": speak the card's Korean and see which syllables were heard right.
export default function SayItBack({ target, cardId }) {
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const voice = useVoice({
    lang: 'ko', maxSeconds: 30,
    onText: async (heard) => {
      try { setResult(await api.speakScore(target, heard, cardId)) } catch (e) { setError(e.message) }
    },
  })

  return (
    <section className="rounded-2xl bg-hanji p-4" aria-label="Say it back">
      <div className="flex items-center gap-3">
        <MicButton voice={voice} label="Say it in Korean" />
        <p className="text-sm">
          {voiceStatus(voice.state) || (result ? 'Tap the mic to try again.' : 'Say it out loud in Korean.')}
        </p>
      </div>
      <ErrorNote error={voice.error || error} />
      {result && voice.state === 'idle' && (
        <div className="reveal mt-4 space-y-3">
          <div className="flex items-baseline gap-2">
            <span className="text-3xl font-semibold tabular-nums text-jjok">{result.score}</span>
            <span className="text-sm text-stone">/ 100, {result.verdict.toLowerCase()}</span>
          </div>
          <p className="ko flex flex-wrap gap-1 text-2xl" aria-label="Syllables">
            {result.alignment.filter((o) => o.op !== 'extra').map((o, i) => (
              <span key={i}
                className={`rounded px-1 ${o.op === 'match' ? 'bg-yeondu-soft' : o.op === 'missing' ? 'bg-bunhong-soft line-through decoration-2' : 'bg-bunhong-soft'}`}
                title={o.op === 'sub' ? `heard ${o.heard}` : o.op}>
                {o.target}
                {o.op === 'sub' && <sub className="ml-0.5 text-xs text-stone">{o.heard}</sub>}
              </span>
            ))}
          </p>
          <p className="text-sm text-stone">Heard: <span className="ko">{result.heard}</span></p>
          {result.hints.length > 0 && (
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {result.hints.map((h) => <li key={h}>{h}</li>)}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}
