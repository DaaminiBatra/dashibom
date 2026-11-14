import { useRef, useState } from 'react'
import { api } from '../lib/api.js'
import { Button, ErrorNote, RELATIONSHIPS, waitForLesson } from '../lib/ui.jsx'
import LessonCard from '../components/LessonCard.jsx'

const MAX_LISTEN_MIN = 10

export default function Capture() {
  const [text, setText] = useState('')
  const [rel, setRel] = useState('colleague')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [made, setMade] = useState(null)
  const [recording, setRecording] = useState(false)
  const [channel, setChannel] = useState('phone')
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

  async function toggleRecording() {
    if (recording) { recRef.current?.stop(); return }
    setError('')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const mime = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : 'audio/mp4'
      const rec = new MediaRecorder(stream, { mimeType: mime })
      const chunks = []
      rec.ondataavailable = (e) => e.data.size && chunks.push(e.data)
      rec.onstop = async () => {
        clearTimeout(timerRef.current)
        stream.getTracks().forEach((t) => t.stop())
        setRecording(false)
        setBusy(true)
        try {
          const r = await api.transcribe(new Blob(chunks, { type: mime }))
          setText((t) => (t ? `${t} ${r.text}` : r.text))
          setChannel('voice')
        } catch (err) { setError(err.message) }
        setBusy(false)
      }
      rec.start()
      recRef.current = rec
      setRecording(true)
      // Listening switches itself off so it is never left running by accident.
      timerRef.current = setTimeout(() => rec.state === 'recording' && rec.stop(), MAX_LISTEN_MIN * 60e3)
    } catch {
      setError('Microphone access was blocked. Allow it in your browser settings to record.')
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="ko text-3xl font-bold text-jjok">기록</h1>
        <p className="text-stone">Something you said today, in English, Hindi or Hinglish.</p>
      </header>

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

        <ErrorNote error={error} />
        <Button type="submit" className="w-full" disabled={busy || recording || text.trim().length < 2}>
          {busy ? 'Saving…' : 'Make it Korean'}
        </Button>
      </form>

      {made && (
        <section className="reveal space-y-2">
          <p className="text-sm text-stone">Saved. It also waits on Today, so you can capture the next moment now.</p>
          <LessonCard moment={made} />
        </section>
      )}
    </div>
  )
}
