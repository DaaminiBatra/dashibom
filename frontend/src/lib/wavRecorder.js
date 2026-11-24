// Records the microphone as a 16 kHz mono WAV file.
// WAV works in every browser (including iPhone Safari) and is accepted by every
// speech-to-text service, unlike webm/mp4 recordings whose support varies.

const TARGET_RATE = 16000

function downsample(buffer, fromRate) {
  if (fromRate === TARGET_RATE) return buffer
  const ratio = fromRate / TARGET_RATE
  const out = new Float32Array(Math.floor(buffer.length / ratio))
  for (let i = 0; i < out.length; i++) {
    const start = Math.floor(i * ratio)
    const end = Math.min(Math.floor((i + 1) * ratio), buffer.length)
    let sum = 0
    for (let j = start; j < end; j++) sum += buffer[j]
    out[i] = sum / Math.max(1, end - start)
  }
  return out
}

function encodeWav(samples) {
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2))
  const str = (o, s) => [...s].forEach((c, i) => view.setUint8(o + i, c.charCodeAt(0)))
  str(0, 'RIFF'); view.setUint32(4, 36 + samples.length * 2, true); str(8, 'WAVE')
  str(12, 'fmt '); view.setUint32(16, 16, true); view.setUint16(20, 1, true)
  view.setUint16(22, 1, true); view.setUint32(24, TARGET_RATE, true)
  view.setUint32(28, TARGET_RATE * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true)
  str(36, 'data'); view.setUint32(40, samples.length * 2, true)
  let o = 44
  for (const s of samples) {
    const v = Math.max(-1, Math.min(1, s))
    view.setInt16(o, v < 0 ? v * 0x8000 : v * 0x7fff, true)
    o += 2
  }
  return new Blob([view], { type: 'audio/wav' })
}

// Must be called directly inside the tap handler (before any await):
// iPhone only lets audio start from a user gesture, otherwise it records silence.
export function startWavRecording() {
  const Ctx = window.AudioContext || window.webkitAudioContext
  const ctx = new Ctx()
  const resumed = ctx.resume()
  return navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
  }).then((stream) => resumed.then(() => setup(ctx, stream)))
    .catch((e) => { ctx.close(); throw e })
}

function setup(ctx, stream) {
  const source = ctx.createMediaStreamSource(stream)
  const proc = ctx.createScriptProcessor(4096, 1, 1)
  const chunks = []
  let peak = 0
  proc.onaudioprocess = (e) => {
    const d = e.inputBuffer.getChannelData(0)
    for (let i = 0; i < d.length; i += 64) peak = Math.max(peak, Math.abs(d[i]))
    chunks.push(new Float32Array(d))
  }
  source.connect(proc)
  proc.connect(ctx.destination)

  const take = () => {
    const total = chunks.reduce((n, c) => n + c.length, 0)
    const all = new Float32Array(total)
    let o = 0
    for (const c of chunks) { all.set(c, o); o += c.length }
    chunks.length = 0
    return { all, total }
  }

  return {
    // Everything recorded since the last flush, without stopping the mic
    // (listening mode sends chunks while it keeps listening).
    flush() {
      const { all, total } = take()
      const p = peak
      peak = 0
      return { blob: encodeWav(downsample(all, ctx.sampleRate)), seconds: total / ctx.sampleRate, peak: p }
    },
    async stop() {
      proc.disconnect(); source.disconnect()
      stream.getTracks().forEach((t) => t.stop())
      const rate = ctx.sampleRate
      await ctx.close()
      const { all, total } = take()
      return { blob: encodeWav(downsample(all, rate)), seconds: total / rate, peak }
    },
  }
}
