import { useRef, useState } from 'react'
import { api } from '../lib/api.js'
import { Button, ErrorNote, RELATIONSHIPS, waitForLesson } from '../lib/ui.jsx'
import LessonCard from '../components/LessonCard.jsx'
import { startWavRecording } from '../lib/wavRecorder.js'
import TryKorean from '../components/TryKorean.jsx'
import ListenMode from '../components/ListenMode.jsx'

const MAX_LISTEN_MIN = 3

export default function Capture() {
  const [text, setText] = useState('')
  const [rel, setRel] = useState('colleague')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [made, setMade] = useState(null)
  const [recording, setRecording] = useState(false)
  const [channel, setChannel] = useState('phone')
  const [status, setStatus] = useState('')
  const [mode, setMode] = useState('day')
  const [koSeed, setKoSeed] = useState('')
  const recRef = useRef(null)
  const timerRef = useRef(null)

  async function submit(e) {
    e.preventDefault()
    setBusy(true); setError(''); setMade(null)
    try {
      const m = await api.addMoment(text.trim(), rel, channel)
      setMade(m); setText(''); setChannel('phone')
      setBusy(false)
      // The lesson is made in the background; you can capture the next moment meanwhile.
      waitForLesson(api, m.id, (done) => setMade((cur) => (cur?.id === done.id ? done : cur)))
        .catch(() => {})
      return
    } catch (err) { setError(err.message) }
    setBusy(false)
  }

  async function finishRecording() {
    clearTimeout(timerRef.current)
    const rec = recRef.current
    recRef.current = null
    setRecording(false)
    if (!rec) return
    setBusy(true)
    try {
      const { blob, seconds, peak } = await rec.stop()
      if (seconds < 0.7) throw new Error('No sound was captured. Tap the mic, speak, then tap stop.')
      if (peak < 0.01) throw new Error('The recording was silent. Check that Dashibom has microphone access.')
      setStatus('Turning your voice into text…')
      const r = await api.transcribe(blob)
      if (!r.text?.trim()) throw new Error('Couldn’t hear any words. Try again a little closer to the phone.')
      if (r.language === 'ko') {
        // They spoke Korean: that belongs in "Try in Korean", where it gets checked.
        setKoSeed(r.text); setMode('ko'); setStatus('')
        setBusy(false)
        return
      }
      setText((t) => (t ? `${t} ${r.text}` : r.text))
      setChannel('voice')
    } catch (err) { setError(err.message) }
    setStatus('')
    setBusy(false)
  }

  function toggleRecording() {
    if (recording) { finishRecording(); return }
    setError('')
    setStatus('Starting the microphone…')
    startWavRecording()   // no await before this: iPhone needs it inside the tap
      .then((rec) => {
        recRef.current = rec
        setRecording(true)
        setStatus('')
        // Listening switches itself off so it is never left running by accident.
        timerRef.current = setTimeout(finishRecording, MAX_LISTEN_MIN * 60e3)
      })
      .catch(() => {
        setStatus('')
        setError('Microphone access was blocked. On iPhone: Settings, then Safari, then Microphone, then Allow.')
      })
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="ko text-3xl font-bold text-jjok">기록</h1>
        <div role="tablist" aria-label="What do you want to do?" className="mt-3 grid grid-cols-3 rounded-xl bg-jjok-soft p-1">
          {[['day', 'From my day'], ['ko', 'Try in Korean'], ['listen', 'Listen']].map(([id, label]) => (
            <button key={id} role="tab" aria-selected={mode === id} onClick={() => setMode(id)}
              className={`min-h-10 rounded-lg text-sm font-medium ${mode === id ? 'bg-paper text-jjok shadow-sm' : 'text-stone'}`}>
              {label}
            </button>
          ))}
        </div>
        <p className="mt-3 text-stone">
          {mode === 'day' ? 'Something you said today, in English, Hindi or Hinglish.'
            : mode === 'ko' ? 'Say or type something in Korean. The tutor checks it and shows the fix.'
              : 'Let Dashibom pick out lines you say during a conversation.'}
        </p>
      </header>
      {mode === 'listen' ? <ListenMode /> : mode === 'ko' ? <TryKorean key={koSeed} initial={koSeed} /> : (<>

      <form onSubmit={submit} className="space-y-5">
        <div className="relative">
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={4} required minLength={2}
            maxLength={600} placeholder="e.g. Kal ki meeting postpone ho gayi"
            className="w-full resize-none rounded-2xl border border-line bg-paper p-4 pr-16 text-lg" />
          <button type="button" onClick={toggleRecording} disabled={busy && !recording}
            aria-label={recording ? 'Stop listening' : 'Record a voice note'}
            className={`absolute bottom-4 right-3 flex size-11 items-center justify-center rounded-full ${recording ? 'bg-bunhong text-meok' : 'bg-jjok-soft text-jjok'}`}>
            {recording ? (
              <span className="size-3.5 rounded-sm bg-meok" />
            ) : (
              <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.8">
                <rect x="9" y="3" width="6" height="11" rx="3" />
                <path d="M5 11a7 7 0 0 0 14 0M12 18v3" strokeLinecap="round" />
              </svg>
            )}
          </button>
        </div>
        {status && <p className="text-sm text-jjok" role="status">{status}</p>}
        <ErrorNote error={error} />
        {recording && (
          <p className="flex items-center gap-2 text-sm" role="status">
            <span className="size-2 animate-pulse rounded-full bg-[#d64561]" />
            Listening. Tap stop when you’re done (switches off after {MAX_LISTEN_MIN} min). Audio is deleted after it’s turned into text.
          </p>
        )}

        <fieldset>
          <legend className="font-medium">Who were you talking to?</legend>
          <p className="text-sm text-stone">This decides how polite the Korean should be.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {RELATIONSHIPS.map((r) => (
              <label key={r.id}
                className={`cursor-pointer rounded-full border px-3.5 py-2 text-sm ${rel === r.id ? 'border-jjok bg-jjok text-white' : 'border-line bg-paper'}`}>
                <input type="radio" name="rel" className="sr-only" checked={rel === r.id}
                  onChange={() => setRel(r.id)} />
                {r.label}
              </label>
            ))}
          </div>
        </fieldset>

        <Button type="submit" className="w-full" disabled={busy || recording || text.trim().length < 2}>
          {busy ? 'Saving…' : 'Make it Korean'}
        </Button>
      </form>

      {made && (
        <section className="reveal space-y-2">
          <p className="text-sm text-stone">Saved. It also waits at the top of Today, so you can capture the next moment now.</p>
          <LessonCard moment={made} />
        </section>
      )}
      </>)}
    </div>
  )
}
