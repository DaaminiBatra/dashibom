import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../lib/api.js'
import { ErrorNote, SpeakButton, timeAgo, toWhom } from '../lib/ui.jsx'
import SayItBack from '../components/SayItBack.jsx'

const GRADES = [
  { g: 1, label: 'Forgot', tone: 'bg-bunhong-soft' },
  { g: 2, label: 'Hard', tone: 'bg-hanji' },
  { g: 3, label: 'Got it', tone: 'bg-yeondu-soft' },
  { g: 4, label: 'Easy', tone: 'bg-jjok-soft' },
]

const x_kind = (card) => card.extra?.kind

function sourceCue(card) {
  if (card.source === 'life') return `From your day, to ${toWhom(card.extra?.relationship)}`
  if (card.source === 'webtoon') return x_kind(card) === 'webtoon_line' ? 'A line from a webtoon' : 'A word from a webtoon'
  if (card.prior_known) return `From ${card.extra?.level_name}, coming back`
  return card.extra?.level_name ? `New, ${card.extra.level_name}` : 'New'
}

export default function Review() {
  const [cards, setCards] = useState(null)
  const [i, setI] = useState(0)
  const [shown, setShown] = useState(false)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(0)
  const [error, setError] = useState('')
  const [decks, setDecks] = useState([])
  const [deck, setDeck] = useState(null)   // null = everything that's due
  const [ahead, setAhead] = useState(false)
  const [params] = useSearchParams()
  const channel = params.get('nudge') ? 'nudge' : 'app'

  useEffect(() => {
    const nudge = params.get('nudge')
    if (nudge) api.nudgeOpened(nudge).catch(() => {})
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    setCards(null); setI(0); setShown(false); setError('')
    api.dueCards(deck, ahead).then(setCards).catch((e) => setError(e.message))
    api.decks().then(setDecks).catch(() => {})
  }, [deck, ahead])

  const pick = (id) => { setAhead(false); setDeck(id); setDone(0) }
  const current = decks.find((d) => d.id === deck)
  const picker = decks.length > 1 && (
    <div className="-mx-5 mb-5 overflow-x-auto px-5" role="tablist" aria-label="Choose what to review">
      <div className="flex w-max gap-2">
        {[{ id: null, name: 'All', due: decks.reduce((n, d) => n + d.due, 0) }, ...decks].map((d) => (
          <button key={d.id ?? 'all'} role="tab" aria-selected={deck === d.id} onClick={() => pick(d.id)}
            className={`min-h-10 whitespace-nowrap rounded-full px-4 text-sm ${deck === d.id
              ? 'bg-jjok text-white' : 'border border-line bg-paper text-meok'}`}>
            {d.name} <span className={deck === d.id ? 'text-white/70' : 'text-stone'}>{d.due}</span>
          </button>
        ))}
      </div>
    </div>
  )

  async function grade(g) {
    setBusy(true); setError('')
    try {
      await api.review(cards[i].id, g, channel)
      setDone((d) => d + 1)
      setShown(false)
      setI((x) => x + 1)
    } catch (e) { setError(e.message) }
    setBusy(false)
  }

  if (error && !cards) return <>{picker}<ErrorNote error={error} /></>
  if (!cards) return <>{picker}<p className="pt-10 text-center text-stone">Loading…</p></>

  const card = cards[i]
  if (!card) {
    return (
      <>{picker}
      <section className="space-y-4 pt-10 text-center">
        <p className="ko text-4xl font-bold text-jjok">잘했어요</p>
        <p className="text-lg">{done ? `${done} cards reviewed.` : `Nothing is due${current ? ` in ${current.name}` : ''} right now.`}</p>
        <p className="text-stone">The next ones will come back when you’re about to forget them.</p>
        {current && current.total > 0 && (
          <button className="block w-full pt-2 text-jjok underline" onClick={() => { setDone(0); setAhead(false); setTimeout(() => setAhead(true)) }}>
            Study {current.name} ahead anyway
          </button>
        )}
        <Link to="/capture" className="inline-block pt-4 text-jjok underline">Capture a moment instead</Link>
      </section>
      </>
    )
  }

  const x = card.extra || {}
  return (
    <section className="flex min-h-[70dvh] flex-col">
      {picker}
      <p className="text-sm tabular-nums text-stone">
        {i + 1} of {cards.length}{current ? `, ${current.name}` : ''}{ahead ? ' (studying ahead)' : ''}
      </p>

      <article className="mt-4 flex flex-1 flex-col rounded-3xl bg-paper px-6 py-8 shadow-[0_1px_0_#DDE0D6,0_12px_32px_-20px_rgba(34,48,107,0.35)]">
        <p className={`text-sm ${card.source === 'life' ? 'text-jjok' : 'text-stone'}`}>{sourceCue(card)}</p>

        <div className="mt-8 flex items-start gap-1">
          <h1 className={`ko flex-1 font-bold leading-snug text-meok ${card.front.length > 14 ? 'text-3xl' : 'text-5xl'}`}>
            {card.front}
          </h1>
          <SpeakButton text={card.front} />
        </div>

        {x.kind !== 'grammar' && /[가-힣]/.test(card.front) && (
          <div className="mt-5">
            <SayItBack key={card.id} target={card.front} cardId={card.id} />
          </div>
        )}

        {shown ? (
          <div className="reveal mt-6 space-y-4 border-t border-line pt-6">
            <p className="text-xl">{card.back}</p>
            {x.romanization && <p className="text-sm text-stone">{x.romanization}</p>}
            {x.kind === 'webtoon_word' && x.context && (
              <p className="rounded-lg bg-hanji px-3 py-2 text-sm">
                <span className="ko">{x.context}</span>
                {x.context_translation && <span className="block text-stone">{x.context_translation}</span>}
              </p>
            )}
            {x.parts?.length > 0 && (
              <ul className="flex flex-wrap gap-2">
                {x.parts.map((p, k) => (
                  <li key={k} className="rounded-lg bg-hanji px-2.5 py-1.5 text-sm">
                    <span className="ko font-bold">{p.korean}</span><span className="text-stone"> {p.meaning}</span>
                  </li>
                ))}
              </ul>
            )}
            {x.mnemonic && <p className="rounded-xl bg-yeondu-soft px-3 py-2 text-sm">{x.mnemonic}</p>}
            {x.context && (
              <blockquote className="border-l-2 border-bunhong pl-3 text-sm text-stone">
                You said “{x.context}”, {timeAgo(x.captured_at)}
              </blockquote>
            )}
          </div>
        ) : (
          <button onClick={() => setShown(true)}
            className="mt-auto min-h-12 rounded-xl border border-line text-jjok hover:border-jjok">
            Show meaning
          </button>
        )}
      </article>

      <ErrorNote error={error} />
      {shown && (
        <div className="mt-4 grid grid-cols-4 gap-2" role="group" aria-label="How well did you remember?">
          {GRADES.map((b) => (
            <button key={b.g} disabled={busy} onClick={() => grade(b.g)}
              className={`min-h-12 rounded-xl text-sm font-medium ${b.tone} disabled:opacity-50`}>
              {b.label}
            </button>
          ))}
        </div>
      )}
    </section>
  )
}
