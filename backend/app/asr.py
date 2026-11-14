"""Speech-to-text.

Default (free hosting): Gemini transcribes the voice note. The audio is sent
once, never written to disk or the database, and only the text is kept.

Optional: local Whisper (faster-whisper) if installed and ASR_ENGINE=whisper,
for a server with enough memory. The Whisper fine-tuning experiment runs
offline (Kaggle) and is compared with `word_error_rate` below.
"""
from __future__ import annotations

import base64
import os
import tempfile
from functools import lru_cache

import httpx

from .config import settings
from .llm import GEMINI_URL

ASR_ENGINE = os.environ.get("ASR_ENGINE", "gemini")

MIME_BY_SUFFIX = {".webm": "audio/webm", ".mp4": "audio/mp4", ".m4a": "audio/mp4",
                  ".wav": "audio/wav", ".mp3": "audio/mp3", ".ogg": "audio/ogg"}

TRANSCRIBE_PROMPT = (
    "Transcribe this voice note exactly as spoken. The speaker may use English, Hindi or "
    "Hinglish (mixed). Write Hindi words in Roman letters the way people type Hinglish on "
    "WhatsApp. Do not translate, summarise or add anything. Return only the transcript."
)


class ASRUnavailable(RuntimeError):
    pass


def _gemini_transcribe(audio_bytes: bytes, suffix: str) -> dict:
    if not settings.gemini_api_key:
        raise ASRUnavailable("Speech-to-text needs GEMINI_API_KEY on the server")
    body = {"contents": [{"role": "user", "parts": [
        {"inline_data": {"mime_type": MIME_BY_SUFFIX.get(suffix, "audio/webm"),
                         "data": base64.b64encode(audio_bytes).decode()}},
        {"text": TRANSCRIBE_PROMPT}]}],
        "generationConfig": {"temperature": 0}}
    r = httpx.post(GEMINI_URL.format(model=settings.gemini_model), json=body,
                   headers={"x-goog-api-key": settings.gemini_api_key}, timeout=60.0)
    if r.status_code != 200:
        raise ASRUnavailable(f"Transcription failed ({r.status_code})")
    try:
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (KeyError, IndexError) as e:
        raise ASRUnavailable("Transcription returned nothing") from e
    return {"text": text, "engine": "gemini"}


@lru_cache(maxsize=1)
def _whisper():
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise ASRUnavailable("faster-whisper is not installed on this server") from e
    return WhisperModel(settings.whisper_model, device="cpu", compute_type="int8")


def _whisper_transcribe(audio_bytes: bytes, suffix: str) -> dict:
    fd, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(audio_bytes)
        segments, info = _whisper().transcribe(path, vad_filter=True, beam_size=1)
        text = " ".join(s.text.strip() for s in segments).strip()
        return {"text": text, "engine": "whisper", "language": info.language}
    finally:
        try:
            os.remove(path)  # never keep audio
        except OSError:
            pass


def transcribe(audio_bytes: bytes, suffix: str = ".webm") -> dict:
    if ASR_ENGINE == "whisper":
        return _whisper_transcribe(audio_bytes, suffix)
    return _gemini_transcribe(audio_bytes, suffix)


def word_error_rate(reference: str, hypothesis: str) -> float:
    """Word error rate = edit distance over words / reference length.
    Used to compare Apple dictation, Gemini, base Whisper and fine-tuned Whisper."""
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
