import { useState } from 'react'
import { Link } from 'react-router-dom'
import { API_URL, api, isDemo, supabase } from '../lib/api.js'
import { Button, ErrorNote } from '../lib/ui.jsx'

function urlBase64ToUint8Array(b64) {
  const pad = '='.repeat((4 - (b64.length % 4)) % 4)
  const raw = atob((b64 + pad).replace(/-/g, '+').replace(/_/g, '/'))
  return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)))
}

export default function Settings({ onExitDemo }) {
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const [token, setToken] = useState('')
  const demo = isDemo()

  async function enableNotifications() {
    setError(''); setMsg('')
    try {
      if (!('serviceWorker' in navigator) || !('PushManager' in window)) {
        throw new Error('On iPhone, add Dashibom to your Home Screen first (Share, then Add to Home Screen), and open it from there.')
      }
      const perm = await Notification.requestPermission()
      if (perm !== 'granted') throw new Error('Notifications were not allowed.')
      const { public_key } = await api.pushKey()
      if (!public_key) throw new Error('Reminders are not set up on the server yet.')
      const reg = await navigator.serviceWorker.ready
      const sub = await reg.pushManager.subscribe({
        userVisibleOnly: true, applicationServerKey: urlBase64ToUint8Array(public_key) })
      await api.subscribe(sub.toJSON())
      setMsg('Reminders are on. They’ll also show on your Apple Watch.')
    } catch (e) { setError(e.message) }
  }

  async function makeToken() {
    setError('')
    try { setToken((await api.captureToken()).token) } catch (e) { setError(e.message) }
  }

  async function exportCsv() {
    const text = await api.exportCsv()
    const url = URL.createObjectURL(new Blob([text], { type: 'text/csv' }))
    Object.assign(document.createElement('a'), { href: url, download: 'dashibom-reviews.csv' }).click()
    URL.revokeObjectURL(url)
  }

  async function deleteAll() {
    if (!window.confirm('Delete all your moments, cards and reviews? This can’t be undone.')) return
    try { await api.deleteData(); setMsg('All your learning data was deleted.') } catch (e) { setError(e.message) }
  }

  return (
    <div className="space-y-8">
      <header className="flex items-center gap-3">
        <Link to="/" className="text-jjok" aria-label="Back to Today">‹ Today</Link>
      </header>
      <h1 className="ko text-3xl font-bold text-jjok">설정</h1>
      <ErrorNote error={error} />
      {msg && <p className="rounded-xl bg-yeondu-soft px-4 py-3 text-sm">{msg}</p>}

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Review reminders</h2>
        <p className="text-sm text-stone">
          Up to three a day. Dashibom learns which hours you actually respond in, and nudges you then.
        </p>
        <Button variant="outline" onClick={enableNotifications} disabled={demo}>Turn on reminders</Button>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Apple Watch capture</h2>
        <p className="text-sm text-stone">
          Make a personal key, then paste it into the Dashibom shortcut. Saying “Hey Siri, run Korean Practice”
          on your watch sends what you say straight here.
        </p>
        <Button variant="outline" onClick={makeToken} disabled={demo}>Make a new watch key</Button>
        {token && (
          <div className="space-y-2 rounded-xl bg-paper p-4 ring-1 ring-line">
            <p className="text-sm">Your key (shown once; making a new one replaces it):</p>
            <code className="block break-all rounded bg-hanji p-2 text-sm">{token}</code>
            <p className="text-sm">Shortcut address:</p>
            <code className="block break-all rounded bg-hanji p-2 text-sm">{API_URL}/capture/shortcut</code>
            <Button variant="quiet" onClick={() => navigator.clipboard?.writeText(token)}>Copy key</Button>
          </div>
        )}
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Rust check</h2>
        <Link to="/rust-check" className="text-jjok underline">Take it again</Link>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Your data</h2>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={exportCsv}>Download my reviews (CSV)</Button>
          <Button variant="outline" onClick={deleteAll} disabled={demo}>Delete all my data</Button>
        </div>
      </section>

      <p className="text-xs text-stone">App version {__BUILD__}</p>
      {demo ? (
        <Button variant="quiet" onClick={onExitDemo}>Exit demo</Button>
      ) : (
        <Button variant="quiet" onClick={() => supabase.auth.signOut()}>Sign out</Button>
      )}
    </div>
  )
}
