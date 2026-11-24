import { useEffect, useState } from 'react'
import { NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { API_URL, api, isDemo, setDemo, supabase } from './lib/api.js'
import AuthPage from './pages/AuthPage.jsx'
import Onboarding from './pages/Onboarding.jsx'
import RustCheck from './pages/RustCheck.jsx'
import Today from './pages/Today.jsx'
import Capture from './pages/Capture.jsx'
import Review from './pages/Review.jsx'
import Read from './pages/Read.jsx'
import Progress from './pages/Progress.jsx'
import Settings from './pages/Settings.jsx'

const TABS = [
  { to: '/', label: 'Today', ko: '오늘' },
  { to: '/capture', label: 'Capture', ko: '기록' },
  { to: '/read', label: 'Read', ko: '읽기' },
  { to: '/review', label: 'Review', ko: '복습' },
  { to: '/progress', label: 'Progress', ko: '성장' },
]

export default function App() {
  const [session, setSession] = useState(undefined)
  const [demo, setDemoState] = useState(false)
  const [profile, setProfile] = useState(null)
  const navigate = useNavigate()
  const location = useLocation()

  // Wake the free server as soon as the app opens, so it's ready by the time you type.
  useEffect(() => { fetch(`${API_URL}/health`).catch(() => {}) }, [])

  useEffect(() => {
    if (!supabase) { setSession(null); return }
    supabase.auth.getSession().then(({ data }) => setSession(data.session))
    const { data } = supabase.auth.onAuthStateChange((_e, s) => setSession(s))
    return () => data.subscription.unsubscribe()
  }, [])

  const signedIn = demo || !!session
  useEffect(() => {
    if (!signedIn) { setProfile(null); return }
    api.me().then(setProfile).catch(() => setProfile({ error: true }))
  }, [signedIn, session?.user?.id])

  const startDemo = () => { setDemo(true); setDemoState(true); navigate('/') }
  const exitDemo = () => { setDemo(false); setDemoState(false); navigate('/') }

  if (session === undefined) return <Splash />
  if (!signedIn) return <AuthPage onDemo={startDemo} configured={!!supabase} />
  if (!profile) return <Splash />
  if (profile.error) {
    return (
      <Shell>
        <p className="mt-16 text-center text-stone">
          Can’t reach the Dashibom server. It may be waking up; refresh in a few seconds.
        </p>
      </Shell>
    )
  }
  if (!profile.consent_at && !isDemo()) {
    return <Onboarding onDone={() => api.me().then(setProfile).then(() => navigate('/rust-check'))} />
  }

  const hideTabs = location.pathname === '/rust-check'
  return (
    <Shell>
      {demo && (
        <div className="flex items-center justify-between bg-yeondu-soft px-4 py-2 text-sm">
          <span>You’re trying the demo with sample data.</span>
          <button className="font-medium text-jjok underline" onClick={exitDemo}>Exit demo</button>
        </div>
      )}
      <main className="flex-1 px-5 pb-28 pt-6">
        <Routes>
          <Route path="/" element={<Today profile={profile} />} />
          <Route path="/capture" element={<Capture />} />
          <Route path="/read" element={<Read />} />
          <Route path="/review" element={<Review />} />
          <Route path="/progress" element={<Progress />} />
          <Route path="/settings" element={<Settings profile={profile} onExitDemo={exitDemo} />} />
          <Route path="/rust-check" element={<RustCheck onDone={() => api.me().then(setProfile)} />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>
      {!hideTabs && (
        <nav aria-label="Main" className="safe-bottom fixed inset-x-0 bottom-0 border-t border-line bg-paper/95 backdrop-blur">
          <ul className="mx-auto flex max-w-lg justify-around pt-2">
            {TABS.map((t) => (
              <li key={t.to}>
                <NavLink
                  to={t.to}
                  end={t.to === '/'}
                  className={({ isActive }) =>
                    `flex min-w-14 flex-col items-center rounded-lg px-2 py-1 ${isActive ? 'text-jjok' : 'text-stone'}`}
                >
                  {({ isActive }) => (
                    <>
                      <span className={`ko text-lg leading-tight ${isActive ? 'font-bold' : ''}`}>{t.ko}</span>
                      <span className="text-[11px]">{t.label}</span>
                    </>
                  )}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      )}
    </Shell>
  )
}

function Shell({ children }) {
  return <div className="mx-auto flex min-h-dvh max-w-lg flex-col">{children}</div>
}

function Splash() {
  return (
    <div className="flex min-h-dvh items-center justify-center">
      <span className="ko text-3xl text-jjok">다시 봄</span>
    </div>
  )
}
