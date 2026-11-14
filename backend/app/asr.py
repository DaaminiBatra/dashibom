"""Speech-to-text with Whisper (faster-whisper, CPU, int8).

Audio is written to a temporary file, transcribed, and deleted immediately.
Only the text is ever stored.

Later milestone: swap in a Whisper model fine-tuned (LoRA) on the learner's
own Hinglish voice notes, and compare word error rate before/after.
"""
from __future__ import annotations

import os
import tempfile
from functools import lru_cache

from .config import settings


class ASRUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _model():
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise ASRUnavailable("faster-whisper is not installed on this server") from e
    return WhisperModel(settings.whisper_model, device="cpu", compute_type="int8")


def transcribe(audio_bytes: bytes, suffix: str = ".webm") -> dict:
    fd, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(audio_bytes)
        segments, info = _model().transcribe(path, vad_filter=True, beam_size=1)
        text = " ".join(s.text.strip() for s in segments).strip()
        return {"text": text, "language": info.language,
                "language_probability": round(info.language_probability, 3)}
    finally:
        try:
            os.remove(path)  # never keep audio
        except OSError:
            pass


def word_error_rate(reference: str, hypothesis: str) -> float:
    """Word error rate = edit distance over words / reference length.
    Used to compare Apple dictation, base Whisper and fine-tuned Whisper."""
    ref, hyp = reference.lower().split(), hypothesis.lower().split()
    if not ref:
        return 0.0 if not hyp else 1.0
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h))
        prev = cur
    return prev[-1] / len(ref)
