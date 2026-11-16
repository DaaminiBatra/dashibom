import { useRef, useState } from 'react'
import { api } from './api.js'
import { startWavRecording } from './wavRecorder.js'

// Tap to start, tap to stop; returns the transcript.
// lang: undefined = English/Hindi/Hinglish, 'ko' = Korean (mistakes kept, not corrected).
export function useVoice({ lang, maxSeconds = 60, onText }) {
  const [state, setState] = useState('idle') // idle | starting | recording | transcribing
  const [error, setError] = useState('')
  const recRef = useRef(null)
  const timerRef = useRef(null)

  async function stop() {
    clearTimeout(timerRef.current)
    const rec = recRef.current
    recRef.current = null
    if (!rec) return
    setState('transcribing')
    try {
      const { blob, seconds, peak } = await rec.stop()
      if (seconds < 0.7) throw new Error('No sound was captured. Tap the mic, speak, then tap stop.')
      if (peak < 0.01) throw new Error('The recording was silent. Check that Dashibom has microphone access.')
      const r = await api.transcribe(blob, lang)
      const text = (r.text || '').trim()
      if (!text) throw new Error('Couldn’t hear any words. Try again a little closer to the phone.')
      onText(text)
    } catch (e) { setError(e.message) }
    setState('idle')
  }

  function toggle() {
    if (state === 'recording') { stop(); return }
    if (state !== 'idle') return
    setError('')
    setState('starting')
    startWavRecording()   // no await before this: iPhone needs it inside the tap
      .then((rec) => {
        recRef.current = rec
        setState('recording')
        timerRef.current = setTimeout(stop, maxSeconds * 1000)
      })
      .catch(() => {
        setState('idle')
        setError('Microphone access was blocked. On iPhone: Settings, then Safari, then Microphone, then Allow.')
      })
  }

  return { state, error, toggle, setError }
}

export function MicButton({ voice, label = 'Record', className = '' }) {
  const rec = voice.state === 'recording'
  const busy = voice.state === 'starting' || voice.state === 'transcribing'
  return (
    <button type="button" onClick={voice.toggle} disabled={busy}
      aria-label={rec ? 'Stop recording' : label}
      className={`flex size-11 shrink-0 items-center justify-center rounded-full disabled:opacity-60 ${rec ? 'bg-bunhong text-meok' : 'bg-jjok-soft text-jjok'} ${className}`}>
      {rec ? (
        <span className="size-3.5 rounded-sm bg-meok" />
      ) : (
        <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.8">
          <rect x="9" y="3" width="6" height="11" rx="3" />
          <path d="M5 11a7 7 0 0 0 14 0M12 18v3" strokeLinecap="round" />
        </svg>
      )}
    </button>
  )
}

export function voiceStatus(state) {
  return { starting: 'Starting the microphone…', recording: 'Listening… tap stop when you’re done.',
           transcribing: 'Listening back to what you said…' }[state] || ''
}
