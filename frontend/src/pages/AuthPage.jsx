import { useState } from 'react'
import { supabase } from '../lib/api.js'
import { Button, ErrorNote } from '../lib/ui.jsx'

export default function AuthPage({ onDemo, configured }) {
  const [mode, setMode] = useState('signin')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')

  async function submit(e) {
    e.preventDefault()
    setBusy(true); setError(''); setInfo('')
    const fn = mode === 'signin' ? supabase.auth.signInWithPassword : supabase.auth.signUp
    const { data, error } = await fn.call(supabase.auth, { email, password })
    setBusy(false)
    if (error) return setError(error.message)
    if (mode === 'signup' && !data.session) {
      setInfo('Check your email and tap the confirmation link, then sign in here.')
      setMode('signin')
    }
  }

  return (
    <div className="mx-auto flex min-h-dvh max-w-lg flex-col px-6 pb-10 pt-16">
      <header>
        <h1 className="ko text-6xl font-bold leading-none text-jjok">다시 봄</h1>
        <p className="mt-3 text-sm text-stone">Dashibom · “spring again” and “seeing again”</p>
        <p className="mt-8 max-w-sm text-xl leading-relaxed">
          Coming back to Korean after a break? Dashibom finds what you still remember
          and turns moments from your own day into Korean you’ll actually use.
        </p>
      </header>

      <form onSubmit={submit} className="mt-10 space-y-3">
        <label className="block">
          <span className="text-sm text-stone">Email</span>
          <input type="email" required autoComplete="email" value={email}
            onChange={(e) => setEmail(e.target.value)} disabled={!configured}
            className="mt-1 w-full rounded-xl border border-line bg-paper px-4 py-3" />
        </label>
        <label className="block">
          <span className="text-sm text-stone">Password</span>
          <input type="password" required minLength={8} value={password}
            autoComplete={mode === 'signin' ? 'current-password' : 'new-password'}
            onChange={(e) => setPassword(e.target.value)} disabled={!configured}
            className="mt-1 w-full rounded-xl border border-line bg-paper px-4 py-3" />
        </label>
        <ErrorNote error={error} />
        {info && <p className="rounded-xl bg-yeondu-soft px-4 py-3 text-sm">{info}</p>}
        <Button type="submit" className="w-full" disabled={busy || !configured}>
          {busy ? 'One moment…' : mode === 'signin' ? 'Sign in' : 'Create account'}
        </Button>
        <button type="button" className="w-full py-2 text-sm text-jjok"
          onClick={() => { setMode(mode === 'signin' ? 'signup' : 'signin'); setError('') }}>
          {mode === 'signin' ? 'New here? Create an account' : 'Already have an account? Sign in'}
        </button>
      </form>

      <div className="mt-auto pt-10">
        <Button variant="outline" className="w-full" onClick={onDemo}>Try the demo, no account needed</Button>
      </div>
    </div>
  )
}
