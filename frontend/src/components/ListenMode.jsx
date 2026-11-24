import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api.js'
import { Button, ErrorNote, RELATIONSHIPS } from '../lib/ui.jsx'
import { startWavRecording } from '../lib/wavRecorder.js'
import InlineLesson from './InlineLesson.jsx'

const MAX_SECONDS = 180
const CHUNK_SECONDS = 20
const STORE_KEY = 'dashibom.voiceprint'
const SENTENCES = [
  'Good morning, I’m reading this so the app can learn my voice.',
  'Aaj office mein meeting thodi lambi chal gayi, but it went well.',
  'I want to practise Korean every day, even for five minutes.',
  'Chalo, let’s get some chai after work and talk about the weekend.',
]

// The voiceprint stays on this phone (never saved on the server).
function loadPrint() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY) || 'null') } catch { return null }
}
function savePrint(p) {
  try { p ? localStorage.setItem(STORE_KEY, JSON.stringify(p)) : localStorage.removeItem(STORE_KEY) } catch { /* private mode */ }
}

export default function ListenMode() {
  const [print, setPrint] = useState(loadPrint)
  return print
    ? <Listener print={print} onRedo={() => { savePrint(null); setPrint(null) }} />
    : <Enroll onDone={(p) => { savePrint(p); setPrint(p) }} />
}

function Enroll({ onDone }) {
  const [clips, setClips] = useState([])
  const [rec, setRec] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const i = clips.length

  function toggle() {
    setError('')
    if (rec) {
      const r = rec
      setRec(null)
      r.stop().then(({ blob, seconds, peak }) => {
        if (seconds < 2 || peak < 0.01) { setError('That was too short or silent. Read the whole sentence, then tap stop.'); return }
        setClips((c) => [...c, blob])
      })
      return
    }
    startWavRecording().then(setRec)   // inside the tap, for iPhone
      .catch(() => setError('Microphone access was blocked. On iPhone: Settings, then Safari, then Microphone, then Allow.'))
  }

  async function finish() {
    setBusy(true); setError('')
    try { onDone(await api.voiceEnroll(clips)) } catch (e) { setError(e.message) }
    setBusy(false)
  }

  return (
    <section className="space-y-4">
      <div className="rounded-2xl bg-jjok-soft p-4 text-sm leading-relaxed">
        <p className="font-medium text-jjok">First, let Dashibom learn your voice</p>
        <p className="mt-1 text-meok">
          Read {SENTENCES.length} short sentences. When you listen later, only speech that sounds like you is
          turned into text; other people’s voices are ignored. Your voice sample is kept on this phone only.
        </p>
      </div>

      <ol className="space-y-2">
        {SENTENCES.map((s, k) => (
          <li key={k} className={`rounded-xl px-4 py-3 ${k === i ? 'bg-paper ring-2 ring-jjok' : k < i ? 'bg-yeondu-soft text-stone' : 'bg-paper text-stone'}`}>
            {k < i ? '✓ ' : ''}{s}
          </li>
        ))}
      </ol>

      {i < SENTENCES.length && (
        <Button className="w-full" variant={rec ? 'outline' : 'primary'} onClick={toggle}>
          {rec ? 'Stop' : `Record sentence ${i + 1}`}
        </Button>
      )}
      {rec && <p className="flex items-center gap-2 text-sm text-jjok" role="status"><span className="size-2 animate-pulse rounded-full bg-bunhong" /> Recording… read the highlighted sentence</p>}
      {i >= 3 && !rec && (
        <Button className="w-full" variant={i < SENTENCES.length ? 'outline' : 'primary'} onClick={finish} disabled={busy}>
          {busy ? 'Learning your voice…' : 'Save my voice sample'}
        </Button>
      )}
      <ErrorNote error={error} />
    </section>
  )
}

function Listener({ print, onRedo }) {
  const [on, setOn] = useState(false)
  const [left, setLeft] = useState(MAX_SECONDS)
  const [stats, setStats] = useState({ kept: 0, dropped: 0, pending: 0 })
  const [items, setItems] = useState([])
  const [error, setError] = useState('')
  const recRef = useRef(null)
  const tickRef = useRef(null)
  const queue = useRef(Promise.resolve())

  useEffect(() => () => stop(true), []) // eslint-disable-line react-hooks/exhaustive-deps

  function send(blob, seconds) {
    if (seconds < 1.5) return
    setStats((s) => ({ ...s, pending: s.pending + 1 }))
    queue.current = queue.current.then(() => api.listenChunk(blob, print)
      .then((r) => {
        setStats((s) => ({ kept: s.kept + r.kept_seconds, dropped: s.dropped + r.dropped_seconds, pending: s.pending - 1 }))
        if (r.suggestions?.length) setItems((cur) => [...cur, ...r.suggestions.map((x) => ({ ...x, key: Math.random() }))])
      })
      .catch((e) => {
        setStats((s) => ({ ...s, pending: s.pending - 1 }))
        setError(e.message)
      }))
  }

  function start() {
    setError(''); setLeft(MAX_SECONDS)
    startWavRecording().then((rec) => {   // inside the tap, for iPhone
      recRef.current = rec
      setOn(true)
      let t = 0
      tickRef.current = setInterval(() => {
        t += 1
        setLeft(MAX_SECONDS - t)
        if (t % CHUNK_SECONDS === 0) { const c = rec.flush(); send(c.blob, c.seconds) }
        if (t >= MAX_SECONDS) stop()
      }, 1000)
    }).catch(() => setError('Microphone access was blocked. On iPhone: Settings, then Safari, then Microphone, then Allow.'))
  }

  function stop(unmounting = false) {
    clearInterval(tickRef.current)
    const rec = recRef.current
    recRef.current = null
    if (!rec) return
    rec.stop().then((c) => { if (!unmounting) send(c.blob, c.seconds) })
    if (!unmounting) setOn(false)
  }

  const mm = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`
  return (
    <section className="space-y-4">
      {on ? (
        <div className="rounded-2xl bg-bunhong-soft p-4" role="status">
          <p className="flex items-center gap-2 font-medium text-meok">
            <span className="size-2.5 animate-pulse rounded-full bg-[#d9466b]" /> Listening · {mm} left
          </p>
          <p className="mt-1 text-sm text-stone">Talk as you normally would. Only your voice is turned into text.</p>
          <Button variant="outline" className="mt-3 w-full" onClick={() => stop()}>Stop listening</Button>
        </div>
      ) : (
        <>
          <p className="text-stone">
            Turn this on during a conversation. After it stops, you’ll get a few lines you said, ready to learn in
            Korean. It switches off by itself after {MAX_SECONDS / 60} minutes, and audio is never saved.
          </p>
          <Button className="w-full" onClick={start}>Start listening</Button>
        </>
      )}

      {(stats.kept > 0 || stats.dropped > 0 || stats.pending > 0) && (
        <p className="text-sm text-stone">
          {stats.pending > 0 ? 'Working on what you said… ' : ''}
          Kept {Math.round(stats.kept)}s of your voice, ignored {Math.round(stats.dropped)}s of other voices.
        </p>
      )}
      <ErrorNote error={error} />

      {items.length > 0 && (
        <ul className="space-y-3">
          {items.map((it) => <Suggestion key={it.key} item={it} onDone={() => setItems((c) => c.filter((x) => x.key !== it.key))} />)}
        </ul>
      )}
      {!on && stats.pending === 0 && (stats.kept > 0 || stats.dropped > 0) && items.length === 0 && (
        <p className="text-stone">Nothing worth learning came up this time.</p>
      )}

      <button className="text-sm text-stone underline" onClick={onRedo} disabled={on}>Record my voice sample again</button>
    </section>
  )
}

function Suggestion({ item, onDone }) {
  const [rel, setRel] = useState(item.relationship)
  const [state, setState] = useState('')
  const [moment, setMoment] = useState(null)
  async function add() {
    setState('adding')
    try { setMoment(await api.addMoment(item.text, rel, 'listening')); setState('added') } catch { setState('error') }
  }
  return (
    <li className="rounded-2xl border border-line bg-paper p-4">
      <p className="text-lg">{item.text}</p>
      {state === 'added' ? (
        <div className="mt-3"><InlineLesson moment={moment} /></div>
      ) : (
        <>
          <label className="mt-3 block text-sm text-stone">Said to
            <select value={rel} onChange={(e) => setRel(e.target.value)}
              className="ml-2 rounded-lg border border-line bg-paper px-2 py-1 text-meok">
              {RELATIONSHIPS.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
            </select>
          </label>
          <div className="mt-3 flex gap-3">
            <Button className="flex-1" onClick={add} disabled={state === 'adding'}>
              {state === 'adding' ? 'Adding…' : state === 'error' ? 'Try again' : 'Make it Korean'}
            </Button>
            <Button variant="quiet" onClick={onDone}>Skip</Button>
          </div>
        </>
      )}
    </li>
  )
}
