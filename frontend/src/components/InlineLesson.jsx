import { useEffect, useState } from 'react'
import { api } from '../lib/api.js'
import { waitForLesson } from '../lib/ui.jsx'
import LessonCard from './LessonCard.jsx'

// Shows a just-captured moment's Korean right where it was captured, and lets
// you add it to your cards (or skip) without going to Today.
export default function InlineLesson({ moment: initial }) {
  const [m, setM] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(null)

  useEffect(() => {
    let live = true
    if (!initial.lesson && initial.status === 'pending') {
      waitForLesson(api, initial.id, (x) => live && setM(x)).catch(() => {})
    }
    return () => { live = false }
  }, [initial.id]) // eslint-disable-line react-hooks/exhaustive-deps

  async function decide(id, approve) {
    setBusy(true)
    try { await api.decide(id, approve); setDone(approve ? 'added' : 'skipped') } catch { /* card stays on Today */ }
    setBusy(false)
  }
  async function retry(id) {
    setBusy(true)
    try {
      await api.retryMoment(id)
      const x = { ...m, status: 'pending', lesson: null }
      setM(x)
      waitForLesson(api, id, setM).catch(() => {})
    } catch { /* stays failed */ }
    setBusy(false)
  }

  if (done) {
    return (
      <p className="rounded-2xl bg-yeondu-soft px-4 py-3 text-sm">
        {done === 'added' ? 'Added to your cards. It will come up in Review.' : 'Skipped.'}
      </p>
    )
  }
  return <LessonCard moment={m} onDecide={m.lesson ? decide : undefined} onRetry={retry} busy={busy} />
}
