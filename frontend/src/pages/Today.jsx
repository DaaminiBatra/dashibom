import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api.js'
import { ErrorNote } from '../lib/ui.jsx'
import LessonCard from '../components/LessonCard.jsx'

function greeting() {
  const h = new Date().getHours()
  if (h < 12) return '좋은 아침이에요'
  if (h < 18) return '안녕하세요'
  return '좋은 저녁이에요'
}

export default function Today({ profile }) {
  const [due, setDue] = useState(null)
  const [moments, setMoments] = useState(null)
  const [busy, setBusy] = useState(false)
  const [showAll, setShowAll] = useState(false)
  const [error, setError] = useState('')

  async function load() {
    try {
      const [d, m, f] = await Promise.all([api.dueCards(), api.moments('pending'), api.moments('failed')])
      // Newest still-being-made first, then failed, then ready lessons by rank.
      const preparing = m.filter((x) => !x.lesson)
      const ready = m.filter((x) => x.lesson)
      setDue(d); setMoments([...preparing, ...f, ...ready])
    } catch (e) { setError(e.message) }
  }
  useEffect(() => { load() }, [])
  // While any lesson is still being prepared, refresh every few seconds.
  const preparing = moments?.some((m) => !m.lesson && m.status === 'pending')
  useEffect(() => {
    if (!preparing) return
    const t = setInterval(load, 4000)
    return () => clearInterval(t)
  }, [preparing])

  async function retry(id) {
    setBusy(true); setError('')
    try { await api.retryMoment(id); await load() } catch (e) { setError(e.message) }
    setBusy(false)
  }

  async function decide(id, approve) {
    setBusy(true)
    try { await api.decide(id, approve); await load() } catch (e) { setError(e.message) }
    setBusy(false)
  }

  const needsRustCheck = profile && profile.theta == null
  const lifeDue = due?.filter((c) => c.source === 'life').length ?? 0

  return (
    <div className="space-y-8">
      <header className="flex items-start justify-between">
        <div>
          <h1 className="ko text-3xl font-bold text-jjok">{greeting()}</h1>
          {profile?.display_name && <p className="text-stone">{profile.display_name}</p>}
        </div>
        <Link to="/settings" aria-label="Settings" className="rounded-full p-2 text-stone hover:bg-paper">
          <svg viewBox="0 0 24 24" className="size-6" fill="none" stroke="currentColor" strokeWidth="1.6">
            <circle cx="12" cy="12" r="3" />
            <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
          </svg>
        </Link>
      </header>

      <ErrorNote error={error} />

      {needsRustCheck && (
        <Link to="/rust-check" className="block rounded-2xl bg-bunhong-soft p-5">
          <p className="font-medium">Take the rust check first</p>
          <p className="text-sm text-stone">About ten minutes. It finds what you still remember and builds your cards.</p>
        </Link>
      )}

      <section>
        {due === null ? (
          <p className="text-stone">Loading…</p>
        ) : due.length ? (
          <Link to="/review" className="flex items-center justify-between rounded-2xl bg-jjok p-5 text-white">
            <div>
              <p className="text-3xl font-semibold tabular-nums">{due.length}</p>
              <p className="text-sm opacity-80">
                cards to review{lifeDue ? `, ${lifeDue} from your own day` : ''}
              </p>
            </div>
            <span className="rounded-xl bg-white/15 px-4 py-2 font-medium">Start review</span>
          </Link>
        ) : (
          <div className="rounded-2xl bg-yeondu-soft p-5">
            <p className="font-medium">Nothing due right now.</p>
            <p className="text-sm text-stone">Capture a moment from your day to make a new card.</p>
          </div>
        )}
      </section>

      <section>
        <div className="flex items-baseline justify-between">
          <h2 className="text-lg font-semibold">From your day</h2>
          <Link to="/capture" className="text-sm text-jjok">Capture a moment</Link>
        </div>
        <div className="mt-3 space-y-3">
          {moments === null ? null : moments.length ? (
            <>
              {(showAll ? moments : moments.slice(0, 8)).map((m) => (
                <LessonCard key={m.id} moment={m} onDecide={decide} onRetry={retry} busy={busy} />
              ))}
              {!showAll && moments.length > 8 && (
                <button className="w-full py-2 text-sm text-jjok" onClick={() => setShowAll(true)}>
                  Show all {moments.length} moments
                </button>
              )}
            </>
          ) : (
            <p className="text-stone">
              No new moments. Say something on your Apple Watch or type it in Capture, and it becomes Korean here.
            </p>
          )}
        </div>
      </section>
    </div>
  )
}
