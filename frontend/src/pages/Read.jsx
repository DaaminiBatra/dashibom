import { useRef, useState } from 'react'
import { api } from '../lib/api.js'
import { Button, ErrorNote, SpeakButton } from '../lib/ui.jsx'

const MAX_WIDTH = 1080
const CHUNK_HEIGHT = 1400

function loadImage(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file)
    const img = new Image()
    img.onload = () => resolve({ img, url })
    img.onerror = () => reject(new Error('That file could not be opened as an image.'))
    img.src = url
  })
}

// Shrink to a phone-width image and cut tall scrolling screenshots into
// pieces, so each request stays small and the reader sees bubbles clearly.
async function prepare(file) {
  const { img, url } = await loadImage(file)
  const scale = Math.min(1, MAX_WIDTH / img.naturalWidth)
  const w = Math.round(img.naturalWidth * scale)
  const h = Math.round(img.naturalHeight * scale)
  const pieces = []
  for (let top = 0; top < h; top += CHUNK_HEIGHT) {
    const ph = Math.min(CHUNK_HEIGHT, h - top)
    if (ph < 120 && pieces.length) break // a sliver at the bottom
    const canvas = document.createElement('canvas')
    canvas.width = w
    canvas.height = ph
    canvas.getContext('2d').drawImage(img, 0, top / scale, img.naturalWidth, ph / scale, 0, 0, w, ph)
    pieces.push(await new Promise((r) => canvas.toBlob(r, 'image/jpeg', 0.85)))
    if (pieces.length >= 6) break
  }
  return { pieces, url }
}

function merge(results) {
  // Neighbouring pieces can both catch a bubble that sits on the cut.
  const lines = results.flatMap((r) => r.lines).filter((l, i, all) => all.findIndex((x) => x.text === l.text) === i)
  const newWords = [...new Set(results.flatMap((r) => r.new_words))]
  const ratios = results.filter((r) => r.known_ratio != null)
  const known = ratios.length ? ratios.reduce((s, r) => s + r.known_ratio, 0) / ratios.length : null
  return { lines, newWords, known, verdict: results.length === 1 ? results[0].verdict : verdictFor(known) }
}

function verdictFor(k) {
  if (k == null) return 'No Korean words found.'
  if (k >= 0.95) return 'Easy: you know almost everything here.'
  if (k >= 0.85) return 'A good level for you: a few new words.'
  if (k >= 0.7) return 'A stretch: lots of new words, take it slowly.'
  return 'Hard for now: try an easier episode, or save a few words.'
}

export default function Read() {
  const input = useRef(null)
  const [preview, setPreview] = useState(null)
  const [progress, setProgress] = useState(null)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')

  async function choose(e) {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setError(''); setResult(null)
    try {
      const { pieces, url } = await prepare(file)
      setPreview(url)
      const results = []
      for (let i = 0; i < pieces.length; i++) {
        setProgress({ done: i, total: pieces.length })
        try { results.push(await api.webtoonRead(pieces[i])) } catch (err) {
          if (!results.length && i === pieces.length - 1) throw err
        }
      }
      if (!results.length) throw new Error('No speech bubbles could be read.')
      setResult(merge(results))
    } catch (err) {
      setError(err.message || 'Reading failed. Try again in a moment.')
    } finally {
      setProgress(null)
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="ko text-3xl font-bold text-jjok">읽기</h1>
        <p className="mt-2 text-stone">
          Add a screenshot from a webtoon you’re reading. Words you already studied stay plain; new ones are
          underlined, so tap them for the meaning.
        </p>
      </header>

      <input ref={input} type="file" accept="image/*" className="sr-only" onChange={choose} aria-label="Choose a screenshot" />
      <Button className="w-full" onClick={() => input.current?.click()} disabled={!!progress}>
        {progress ? `Reading part ${progress.done + 1} of ${progress.total}…` : result ? 'Read another screenshot' : 'Choose a screenshot'}
      </Button>
      <p className="-mt-4 text-xs text-stone">The image is read and then thrown away. It is never saved.</p>

      <ErrorNote error={error} />

      {preview && progress && (
        <img src={preview} alt="Your screenshot" className="max-h-64 w-full rounded-xl object-contain opacity-60" />
      )}

      {result && <ReadResult result={result} />}
    </div>
  )
}

function ReadResult({ result }) {
  const pct = result.known == null ? null : Math.round(result.known * 100)
  return (
    <section className="space-y-4" aria-live="polite">
      <div className="rounded-2xl bg-jjok-soft p-4">
        {pct != null && (
          <p className="text-meok"><span className="text-3xl font-bold text-jjok">{pct}%</span> of these words you’ve studied</p>
        )}
        <p className="mt-1 text-sm text-stone">{result.verdict}</p>
        {pct != null && (
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-paper" aria-hidden="true">
            <div className="h-full bg-yeondu" style={{ width: `${pct}%` }} />
          </div>
        )}
      </div>
      {result.lines.length === 0 && (
        <p className="text-stone">No Korean text was found. Try a screenshot where the speech bubbles are large and clear.</p>
      )}
      <ol className="space-y-3">
        {result.lines.map((line, i) => <Line key={i} line={line} />)}
      </ol>
    </section>
  )
}

function Line({ line }) {
  const [open, setOpen] = useState(null)
  const [showTr, setShowTr] = useState(false)
  const [saved, setSaved] = useState({})

  async function save(kind, korean, meaning) {
    setSaved((s) => ({ ...s, [korean]: 'saving' }))
    try {
      const r = await api.webtoonSave({ kind, korean, meaning, line: line.text, translation: line.translation })
      setSaved((s) => ({ ...s, [korean]: r.duplicate ? 'already' : 'saved' }))
    } catch {
      setSaved((s) => ({ ...s, [korean]: 'error' }))
    }
  }
  const label = (k) => ({ saving: 'Saving…', saved: 'Saved to Review', already: 'Already in Review', error: 'Couldn’t save, tap to retry' }[saved[k]])

  const word = open != null ? line.words[open] : null
  return (
    <li className="rounded-2xl border border-line bg-paper p-4">
      <div className="flex items-start gap-2">
        <p className="ko flex-1 text-xl leading-relaxed">
          {line.words.map((w, j) => (
            <span key={j}>
              {w.new.length ? (
                <button type="button" onClick={() => setOpen(open === j ? null : j)} aria-expanded={open === j}
                  className={`rounded px-0.5 underline decoration-bunhong decoration-2 underline-offset-4 ${open === j ? 'bg-bunhong-soft' : ''}`}>
                  {w.text}
                </button>
              ) : w.text}
              {j < line.words.length - 1 ? ' ' : ''}
            </span>
          ))}
        </p>
        <SpeakButton text={line.text} />
      </div>

      {word && (
        <div className="mt-3 space-y-2 rounded-xl bg-hanji p-3">
          {word.new.map((lemma) => (
            <div key={lemma} className="flex items-center justify-between gap-3">
              <p><span className="ko font-bold">{lemma}</span>
                <span className="text-stone">{word.glosses?.[lemma] ? ` · ${word.glosses[lemma]}` : ''}</span>
                {word.dictionary?.[lemma] && (
                  <span className="block text-xs text-stone">
                    {word.dictionary[lemma].found ? 'Checked in the learners’ dictionary' : 'Not in the learners’ dictionary, may be slang or a name'}
                  </span>
                )}</p>
              <button type="button" disabled={saved[lemma] === 'saving' || saved[lemma] === 'saved' || saved[lemma] === 'already'}
                onClick={() => save('word', lemma, word.glosses?.[lemma] || '')}
                className="shrink-0 text-sm font-medium text-jjok underline disabled:no-underline disabled:text-stone">
                {label(lemma) || 'Save word'}
              </button>
            </div>
          ))}
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
        {line.translation && (
          <button type="button" className="text-jjok underline" onClick={() => setShowTr(!showTr)}>
            {showTr ? 'Hide translation' : 'Show translation'}
          </button>
        )}
        <button type="button" className="text-jjok underline disabled:no-underline disabled:text-stone"
          disabled={['saving', 'saved', 'already'].includes(saved[line.text])}
          onClick={() => save('line', line.text, line.translation || '')}>
          {label(line.text) || 'Save line'}
        </button>
      </div>
      {showTr && <p className="mt-2 text-stone">{line.translation}</p>}
    </li>
  )
}
