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
import time
import tempfile
from functools import lru_cache

import httpx

from .config import settings
from .llm import LLMError, generate, response_text

ASR_ENGINE = os.environ.get("ASR_ENGINE", "auto")  # auto = Groq if keyed, else Gemini
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
# A short example in the target style nudges Whisper to write Hindi in Roman letters.
HINGLISH_PROMPT = "Haan, aaj office mein meeting thi. I'll send the file after lunch, theek hai?"

MIME_BY_SUFFIX = {".webm": "audio/webm", ".mp4": "audio/mp4", ".m4a": "audio/mp4",
                  ".wav": "audio/wav", ".mp3": "audio/mp3", ".ogg": "audio/ogg"}

TRANSCRIBE_PROMPT = (
    "Transcribe this voice note exactly as spoken. The speaker may use English, Hindi or "
    "Hinglish (mixed). Write Hindi words in Roman letters the way people type Hinglish on "
    "WhatsApp. Do not translate, summarise or add anything. Return only the transcript."
)


class ASRUnavailable(RuntimeError):
    pass


KOREAN_PROMPT = (
    "Transcribe this Korean speech exactly as spoken, in Hangul. The speaker is a learner: "
    "keep their mistakes, do not correct grammar or pronunciation, do not translate. "
    "Return only the transcript."
)


def _gemini_transcribe(audio_bytes: bytes, suffix: str, language: str | None = None) -> dict:
    if not settings.gemini_api_key:
        raise ASRUnavailable("Speech-to-text needs GEMINI_API_KEY on the server")
    body = {"contents": [{"role": "user", "parts": [
        {"inline_data": {"mime_type": MIME_BY_SUFFIX.get(suffix, "audio/webm"),
                         "data": base64.b64encode(audio_bytes).decode()}},
        {"text": KOREAN_PROMPT if language == "ko" else TRANSCRIBE_PROMPT}]}],
        "generationConfig": {"temperature": 0}}
    try:
        text = response_text(generate(body, settings.gemini_api_key, timeout=60.0)).strip()
    except LLMError as e:
        raise ASRUnavailable(f"Transcription failed: {e}") from e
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


def _groq_transcribe(audio_bytes: bytes, suffix: str, language: str | None = None) -> dict:
    """Whisper Large v3 Turbo on Groq: very fast, billed per second of audio."""
    data = {"model": settings.groq_asr_model, "response_format": "verbose_json",
            "temperature": "0"}
    if language:
        data["language"] = language
    else:
        data["prompt"] = HINGLISH_PROMPT
    started = time.perf_counter()
    r = httpx.post(GROQ_URL, headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                   data=data, files={"file": (f"note{suffix}", audio_bytes,
                                              MIME_BY_SUFFIX.get(suffix, "audio/wav"))},
                   timeout=30.0)
    ms = round((time.perf_counter() - started) * 1000)
    print(f"[groq] {settings.groq_asr_model} -> {r.status_code} in {ms} ms", flush=True)
    if r.status_code != 200:
        raise ASRUnavailable(f"Groq transcription failed ({r.status_code}): {r.text[:200]}")
    body = r.json()
    detected = str(body.get("language") or "").lower()
    if not language and detected in ("korean", "ko"):
        # They spoke Korean in English/Hinglish mode: transcribe again in Korean,
        # otherwise the Hinglish hint makes Whisper write Korean in Roman letters.
        out = _groq_transcribe(audio_bytes, suffix, "ko")
        return {**out, "language": "ko", "switched_to_korean": True}
    return {"text": (body.get("text") or "").strip(), "engine": "groq-whisper",
            "language": "ko" if detected in ("korean", "ko") else detected, "ms": ms}


def transcribe(audio_bytes: bytes, suffix: str = ".webm", language: str | None = None) -> dict:
    """language=None: English/Hindi/Hinglish voice notes. language="ko": Korean speech."""
    if ASR_ENGINE == "whisper":
        return _whisper_transcribe(audio_bytes, suffix)
    if ASR_ENGINE in ("auto", "groq") and settings.groq_api_key:
        try:
            return _groq_transcribe(audio_bytes, suffix, language)
        except (ASRUnavailable, httpx.HTTPError) as e:
            print(f"[groq] falling back to Gemini: {e}", flush=True)
    return _gemini_transcribe(audio_bytes, suffix, language)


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
