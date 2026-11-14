import { useState } from 'react'
import { api } from '../lib/api.js'
import { Button, ErrorNote } from '../lib/ui.jsx'

const LEVELS = [
  { v: 0, label: 'I’m starting fresh' },
  { v: 1, label: 'Sejong Korean 1' },
  { v: 2, label: 'Sejong Korean 2' },
  { v: 3, label: 'Sejong Korean 3' },
  { v: 4, label: 'Sejong Korean 4' },
  { v: 5, label: 'Beyond book 4 (intermediate)' },
]

export default function Onboarding({ onDone }) {
  const [name, setName] = useState('')
  const [level, setLevel] = useState(4)
  const [gap, setGap] = useState('')
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(e) {
    e.preventDefault()
    setBusy(true); setError('')
    try {
      await api.setup({ display_name: name || null, completed_level: level,
                        gap_months: gap === '' ? null : Number(gap), consent })
      onDone()
    } catch (err) { setError(err.message); setBusy(false) }
  }

  return (
    <form onSubmit={submit} className="mx-auto max-w-lg space-y-7 px-6 py-12">
      <h1 className="ko text-4xl font-bold text-jjok">반가워요</h1>
      <p className="-mt-4 text-stone">Good to have you back. Three quick questions.</p>

      <label className="block">
        <span className="font-medium">What should we call you?</span>
        <input value={name} onChange={(e) => setName(e.target.value)}
          className="mt-2 w-full rounded-xl border border-line bg-paper px-4 py-3" />
      </label>

      <fieldset>
        <legend className="font-medium">The last book you finished</legend>
        <div className="mt-2 grid gap-2">
          {LEVELS.map((l) => (
            <label key={l.v}
              className={`flex cursor-pointer items-center gap-3 rounded-xl border px-4 py-3 ${level === l.v ? 'border-jjok bg-jjok-soft' : 'border-line bg-paper'}`}>
              <input type="radio" name="level" className="accent-jjok" checked={level === l.v}
                onChange={() => setLevel(l.v)} />
              {l.label}
            </label>
          ))}
        </div>
      </fieldset>

      <label className="block">
        <span className="font-medium">Roughly how many months since you last studied?</span>
        <input type="number" min="0" max="240" inputMode="numeric" value={gap}
          onChange={(e) => setGap(e.target.value)}
          className="mt-2 w-32 rounded-xl border border-line bg-paper px-4 py-3" />
      </label>

      <div className="rounded-2xl bg-paper p-5 text-sm leading-relaxed ring-1 ring-line">
        <p className="font-medium text-meok">How your data is used</p>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-stone">
          <li>Voice recordings are turned into text and deleted straight away. Audio is never stored.</li>
          <li>Only you can see your moments, cards and reviews.</li>
          <li>Anonymous review statistics may be used in a small study on how people remember words.</li>
          <li>You can delete everything any time in Settings.</li>
        </ul>
        <label className="mt-4 flex items-start gap-3">
          <input type="checkbox" className="mt-1 size-4 accent-jjok" checked={consent}
            onChange={(e) => setConsent(e.target.checked)} />
          <span className="text-meok">I agree</span>
        </label>
      </div>

      <ErrorNote error={error} />
      <Button type="submit" className="w-full" disabled={!consent || busy}>
        {busy ? 'Saving…' : 'Continue to the rust check'}
      </Button>
    </form>
  )
}
