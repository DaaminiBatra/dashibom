export const RELATIONSHIPS = [
  { id: 'manager', label: 'Manager', hint: 'formal' },
  { id: 'colleague', label: 'Colleague', hint: 'polite' },
  { id: 'stranger', label: 'Someone new', hint: 'polite' },
  { id: 'family_elder', label: 'Elder in family', hint: 'polite' },
  { id: 'friend', label: 'Friend', hint: 'casual' },
  { id: 'sibling', label: 'Sibling', hint: 'casual' },
  { id: 'self', label: 'Myself', hint: 'casual' },
]
export const relLabel = (id) => RELATIONSHIPS.find((r) => r.id === id)?.label ?? id
const TO_WHOM = {
  manager: 'your manager', colleague: 'a colleague', stranger: 'someone new',
  family_elder: 'an elder in your family', friend: 'a friend', sibling: 'your sibling', self: 'yourself',
}
export const toWhom = (id) => TO_WHOM[id] ?? 'someone'

export const POLITENESS = {
  formal: 'Formal (합쇼체)',
  polite: 'Polite (해요체)',
  casual: 'Casual (반말)',
}

export function speak(text) {
  if (!('speechSynthesis' in window)) return
  window.speechSynthesis.cancel()
  const u = new SpeechSynthesisUtterance(text)
  u.lang = 'ko-KR'
  u.rate = 0.9
  const voice = window.speechSynthesis.getVoices().find((v) => v.lang.startsWith('ko'))
  if (voice) u.voice = voice
  window.speechSynthesis.speak(u)
}

export function Button({ variant = 'primary', className = '', ...props }) {
  const styles = {
    primary: 'bg-jjok text-white hover:bg-[#1a2554] disabled:opacity-50',
    quiet: 'bg-transparent text-jjok hover:bg-jjok-soft',
    outline: 'border border-line bg-paper text-meok hover:border-jjok',
  }
  return (
    <button
      className={`min-h-11 rounded-xl px-4 font-medium transition-colors ${styles[variant]} ${className}`}
      {...props}
    />
  )
}

export function SpeakButton({ text, className = '' }) {
  return (
    <button
      type="button"
      onClick={() => speak(text)}
      aria-label="Play pronunciation"
      className={`inline-flex size-10 items-center justify-center rounded-full text-jjok hover:bg-jjok-soft ${className}`}
    >
      <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.8">
        <path d="M4 9v6h4l5 4V5L8 9H4z" strokeLinejoin="round" />
        <path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12" strokeLinecap="round" />
      </svg>
    </button>
  )
}

export function ErrorNote({ error }) {
  if (!error) return null
  return <p role="alert" className="rounded-xl bg-bunhong-soft px-4 py-3 text-sm text-meok">{error}</p>
}

export function timeAgo(iso) {
  if (!iso) return ''
  const d = (Date.now() - new Date(iso)) / 864e5
  if (d < 1 / 24) return 'just now'
  if (d < 1) return `${Math.round(d * 24)}h ago`
  if (d < 2) return 'yesterday'
  return new Date(iso).toLocaleDateString(undefined, { weekday: 'long' })
}

// Poll a moment until its lesson is ready (or it failed). Gives up after ~3 minutes.
export async function waitForLesson(api, id, onUpdate) {
  for (let i = 0; i < 90; i++) {
    const m = await api.moment(id)
    if (m.lesson || m.status === 'failed') { onUpdate(m); return m }
    await new Promise((r) => setTimeout(r, 2000))
  }
  return null
}
