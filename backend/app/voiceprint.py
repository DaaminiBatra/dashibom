"""A small, dependency-free speaker check for listening mode.

Goal: in a recording that may contain other people, keep only the stretches
that sound like the learner, so other people's words are never transcribed.

Method (classic, runs in numpy on a 512 MB server):
  1. Energy-based voice activity detection splits audio into speech segments.
  2. Each segment -> MFCCs (20 coefficients, 25 ms frames, 10 ms hop).
  3. Embedding = mean and standard deviation of MFCC 1-19 and their deltas
     over voiced frames, L2-normalised.
  4. Enrolment averages a few sentences; a segment is "you" when its cosine
     similarity to that average clears a threshold set from the enrolment
     sentences themselves.

Honest limits: this is far weaker than a neural speaker model (x-vector /
ECAPA). Short segments (< ~1.5 s), noisy rooms and similar-sounding voices
make it err. `ml/speaker_eval.py` measures its equal error rate on labelled
clips, so the limit is quantified rather than hidden.

The voiceprint itself never touches the database: the app keeps it on the
learner's phone and sends it with each listening request.
"""
from __future__ import annotations

import io
import wave

import numpy as np

RATE = 16000
FRAME = 400        # 25 ms
HOP = 160          # 10 ms
N_FFT = 512
N_MELS = 26
N_MFCC = 20
MIN_SEGMENT_S = 1.0
DIM = 4 * (N_MFCC - 1)
VERSION = 1


class AudioError(ValueError):
    pass


def read_wav(data: bytes) -> np.ndarray:
    """16-bit PCM WAV -> float32 mono at 16 kHz (the app's recorder format)."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            raw = w.readframes(n)
    except (wave.Error, EOFError) as e:
        raise AudioError("Expected a WAV recording.") from e
    if width != 2:
        raise AudioError("Expected 16-bit audio.")
    x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    if rate != RATE:  # simple linear resample; the app already sends 16 kHz
        x = np.interp(np.arange(0, len(x), rate / RATE), np.arange(len(x)), x).astype(np.float32)
    return x


def write_wav(x: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def _frames(x: np.ndarray) -> np.ndarray:
    if len(x) < FRAME:
        x = np.pad(x, (0, FRAME - len(x)))
    n = 1 + (len(x) - FRAME) // HOP
    idx = np.arange(FRAME)[None, :] + HOP * np.arange(n)[:, None]
    return x[idx]


def _mel_filters() -> np.ndarray:
    def hz_to_mel(f):
        return 2595 * np.log10(1 + f / 700)

    def mel_to_hz(m):
        return 700 * (10 ** (m / 2595) - 1)

    mels = np.linspace(hz_to_mel(60), hz_to_mel(RATE / 2), N_MELS + 2)
    bins = np.floor((N_FFT + 1) * mel_to_hz(mels) / RATE).astype(int)
    fb = np.zeros((N_MELS, N_FFT // 2 + 1))
    for m in range(1, N_MELS + 1):
        l, c, r = bins[m - 1], bins[m], bins[m + 1]
        if c > l:
            fb[m - 1, l:c] = (np.arange(l, c) - l) / (c - l)
        if r > c:
            fb[m - 1, c:r] = (r - np.arange(c, r)) / (r - c)
    return fb


_FB = _mel_filters()
_DCT = np.cos(np.pi / N_MELS * (np.arange(N_MELS)[None, :] + 0.5) * np.arange(N_MFCC)[:, None])
_WINDOW = np.hamming(FRAME)


def mfcc(x: np.ndarray) -> np.ndarray:
    x = np.append(x[0], x[1:] - 0.97 * x[:-1])          # pre-emphasis
    spec = np.abs(np.fft.rfft(_frames(x) * _WINDOW, N_FFT)) ** 2
    return np.log(spec @ _FB.T + 1e-10) @ _DCT.T         # (frames, 20)


def frame_energy_db(x: np.ndarray) -> np.ndarray:
    return 10 * np.log10((_frames(x) ** 2).mean(axis=1) + 1e-10)


def segments(x: np.ndarray, min_len_s: float = MIN_SEGMENT_S) -> list[tuple[int, int]]:
    """Speech stretches as (start, end) sample indices. A frame is speech when
    it is within 30 dB of the loudest frame and above an absolute floor;
    pauses shorter than 0.4 s don't split a segment."""
    if len(x) < FRAME:
        return []
    e = frame_energy_db(x)
    voiced = (e > e.max() - 30) & (e > -50)
    gap = int(0.4 * RATE / HOP)
    out, start, silent = [], None, 0
    for i, v in enumerate(voiced):
        if v:
            start = i if start is None else start
            silent = 0
        elif start is not None:
            silent += 1
            if silent > gap:
                out.append((start, i - silent + 1))
                start, silent = None, 0
    if start is not None:
        out.append((start, len(voiced) - silent))
    min_frames = int(min_len_s * RATE / HOP)
    return [(s * HOP, e * HOP + FRAME) for s, e in out if e - s >= min_frames]


def embed(x: np.ndarray) -> np.ndarray | None:
    """Fixed-length voice embedding for one stretch of speech."""
    if len(x) < MIN_SEGMENT_S * RATE / 2:
        return None
    c = mfcc(x)
    e = frame_energy_db(x)[: len(c)]
    c = c[e > e.max() - 30]                              # voiced frames only
    if len(c) < 20:
        return None
    c = c[:, 1:]                                         # drop c0 (loudness)
    d = np.gradient(c, axis=0)
    v = np.concatenate([c.mean(0), c.std(0), d.mean(0), d.std(0)])
    v = (v - v.mean()) / (v.std() + 1e-9)
    return v / (np.linalg.norm(v) + 1e-9)


def cosine(a, b) -> float:
    a, b = np.asarray(a, float), np.asarray(b, float)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def enroll(clips: list[np.ndarray]) -> dict:
    """Average several read sentences into one voiceprint. The threshold sits a
    margin below the lowest sentence-to-print similarity, so the learner's own
    voice passes even on an off day."""
    embs = [e for c in clips if (e := embed(c)) is not None]
    if len(embs) < 2:
        raise AudioError("Need at least 2 clear sentences to learn your voice.")
    centre = np.mean(embs, axis=0)
    centre /= np.linalg.norm(centre)
    sims = [cosine(e, centre) for e in embs]
    threshold = float(np.clip(min(sims) - 0.08, 0.55, 0.9))
    return {"version": VERSION, "vector": [round(float(v), 5) for v in centre],
            "threshold": round(threshold, 3), "clips": len(embs)}


def check_print(vp: dict) -> np.ndarray:
    v = np.asarray((vp or {}).get("vector") or [], float)
    if vp.get("version") != VERSION or v.shape != (DIM,):
        raise AudioError("Voice sample is out of date. Record it again in Listen.")
    return v


def keep_my_speech(x: np.ndarray, vp: dict) -> dict:
    """Split into speech segments, keep the ones that match the voiceprint.
    Returns the kept audio plus per-segment scores (for the evaluation)."""
    centre, thr = check_print(vp), float(vp["threshold"])
    kept, report = [], []
    for s, e in segments(x):
        emb = embed(x[s:e])
        sim = cosine(emb, centre) if emb is not None else 0.0
        mine = sim >= thr
        report.append({"start": round(s / RATE, 2), "end": round(e / RATE, 2),
                       "similarity": round(sim, 3), "kept": mine})
        if mine:
            kept.append(x[s:e])
            kept.append(np.zeros(int(0.3 * RATE), np.float32))  # short pause between segments
    audio = np.concatenate(kept) if kept else np.zeros(0, np.float32)
    kept_s = sum(r["end"] - r["start"] for r in report if r["kept"])
    dropped_s = sum(r["end"] - r["start"] for r in report if not r["kept"])
    return {"audio": audio, "segments": report,
            "kept_seconds": round(kept_s, 1), "dropped_seconds": round(dropped_s, 1)}


def equal_error_rate(genuine: list[float], impostor: list[float]) -> tuple[float, float]:
    """EER and the threshold where false accepts ~= false rejects."""
    g, i = np.asarray(genuine, float), np.asarray(impostor, float)
    best_gap, best = 2.0, (1.0, 0.0)
    for t in np.unique(np.concatenate([g, i])):
        far, frr = float((i >= t).mean()), float((g < t).mean())
        if abs(far - frr) < best_gap:
            best_gap, best = abs(far - frr), ((far + frr) / 2, float(t))
    return best
