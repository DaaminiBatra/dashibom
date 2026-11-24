import { createClient } from '@supabase/supabase-js'
import { demoApi } from './demo.js'

const SUPABASE_URL = import.meta.env.VITE_SUPABASE_URL
const SUPABASE_KEY = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY
export const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')

export const supabase = SUPABASE_URL && SUPABASE_KEY
  ? createClient(SUPABASE_URL, SUPABASE_KEY)
  : null

async function token() {
  const { data } = await supabase.auth.getSession()
  return data.session?.access_token
}

async function call(path, { method = 'GET', body, raw } = {}) {
  const headers = { Authorization: `Bearer ${await token()}` }
  if (body && !(body instanceof FormData)) headers['Content-Type'] = 'application/json'
  let res
  try {
    res = await fetch(`${API_URL}${path}`, {
      method, headers,
      body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new Error('Can’t reach the Dashibom server. It may be waking up; try again in a few seconds.')
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status}).`
    try { msg = (await res.json()).detail || msg } catch { /* not JSON */ }
    throw new Error(typeof msg === 'string' ? msg : 'Something in the request was invalid.')
  }
  return raw ? res.text() : res.json()
}

const realApi = {
  me: () => call('/me'),
  setup: (body) => call('/me/setup', { method: 'POST', body }),
  captureToken: () => call('/me/capture-token', { method: 'POST' }),
  deleteData: () => call('/me/data', { method: 'DELETE' }),
  rustStart: () => call('/rustcheck/start', { method: 'POST' }),
  rustAnswer: (sid, item_id, choice) =>
    call(`/rustcheck/${sid}/answer`, { method: 'POST', body: { item_id, choice } }),
  addMoment: (text, relationship, channel = 'phone') =>
    call('/moments', { method: 'POST', body: { text, relationship, channel } }),
  moments: (status = 'pending') => call(`/moments?status=${status}`),
  moment: (id) => call(`/moments/${id}`),
  decide: (id, approve) => call(`/moments/${id}/decision`, { method: 'POST', body: { approve } }),
  retryMoment: (id) => call(`/moments/${id}/retry`, { method: 'POST' }),
  transcribe: (blob, lang) => {
    const fd = new FormData()
    fd.append('audio', blob, 'note.wav')
    return call(`/transcribe${lang ? `?lang=${lang}` : ''}`, { method: 'POST', body: fd })
  },
  speakScore: (target, heard, card_id) =>
    call('/speak/score', { method: 'POST', body: { target, heard, card_id: card_id || null } }),
  speakCheck: (korean, relationship, meaning, input) =>
    call('/speak/check', { method: 'POST', body: { korean, relationship, meaning, input } }),
  webtoonRead: (blob) => {
    const fd = new FormData()
    fd.append('image', blob, 'panel.jpg')
    return call('/webtoon/read', { method: 'POST', body: fd })
  },
  webtoonSave: (item) => call('/webtoon/save', { method: 'POST', body: item }),
  dueCards: (deck, ahead, lessons) =>
    call(`/cards/due?limit=30${deck ? `&deck=${deck}` : ''}${ahead ? '&ahead=true' : ''}${lessons?.length ? `&lessons=${lessons.join(',')}` : ''}`),
  decks: () => call('/cards/decks'),
  voiceEnroll: (blobs) => {
    const fd = new FormData()
    blobs.forEach((b, i) => fd.append('clips', b, `s${i}.wav`))
    return call('/voice/enroll', { method: 'POST', body: fd })
  },
  listenChunk: (blob, voiceprint) => {
    const fd = new FormData()
    fd.append('audio', blob, 'chunk.wav')
    fd.append('voiceprint_json', JSON.stringify(voiceprint))
    return call('/listen/chunk', { method: 'POST', body: fd })
  },
  review: (id, grade, channel = 'app') =>
    call(`/cards/${id}/review`, { method: 'POST', body: { grade, channel } }),
  stats: () => call('/stats'),
  exportCsv: () => call('/export/reviews.csv', { raw: true }),
  pushKey: () => fetch(`${API_URL}/push/key`).then((r) => r.json()),
  subscribe: (sub) => call('/push/subscribe', { method: 'POST', body: sub }),
  nudgeOpened: (id) => call(`/nudges/${id}/opened`, { method: 'POST' }),
}

let demo = false
export const setDemo = (on) => { demo = on }
export const isDemo = () => demo
export const api = new Proxy({}, { get: (_, k) => (demo ? demoApi : realApi)[k] })
