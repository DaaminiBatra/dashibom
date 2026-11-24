"""Webtoon reading: screenshot -> speech bubbles -> words you know / don't know.

1. READ    A vision model reads the Korean in the speech bubbles, in reading
           order, exactly as written (Groq-hosted Qwen vision first, Gemini as
           backup). The image is never stored.
2. SPLIT   The Korean analyser splits each line into stems and endings, so
           먹었어요 is matched to 먹다, a word the learner may already know.
3. MARK    Each content word is marked known / new against the learner's
           words (rust-check bank, their cards).
4. EXPLAIN One text-model call glosses only the new words and translates each
           line, so the learner reads the Korean first and checks after.

Evaluation: character error rate (CER) of the OCR against hand-typed panels,
see `cer` and ml/ocr_eval.py.
"""
from __future__ import annotations

import base64
import time

import httpx

from . import korean_nlp as nlp
from . import krdict
from .config import settings
from .korean_speech import normalize
from .llm import (GEMINI_URL, GROQ_CHAT_URL, LLMError, _record, candidate_models,
                  parse_json, response_text)

GROQ_VISION_MODELS = ["qwen/qwen3.8-27b", "qwen/qwen3.6-27b",
                      "meta-llama/llama-4-scout-17b-16e-instruct"]

OCR_PROMPT = """This is a screenshot from a Korean webtoon or comic.
Read every speech bubble, thought bubble and caption that contains Korean, in natural
reading order (top to bottom; within a row, left to right).
Copy the Korean EXACTLY as written: same spelling, spacing and punctuation. Do not
correct, translate, or add anything. Skip sound effects drawn as art, and skip UI text
such as app buttons, page numbers, likes and comments.
Return JSON only: {"bubbles": [{"text": "..."}]}
If there is no Korean text, return {"bubbles": []}."""

GLOSS_PROMPT = """You are helping an Indian learner of Korean ({level}) read a webtoon.
Lines from the panel, numbered:
{lines}
Words in dictionary form that the learner probably doesn't know yet:
{words}
Return JSON only:
{{"translations": ["natural English translation of line 0", "... line 1", ...],
  "glosses": {{"<word>": "short English meaning (max 6 words)"}}}}
Give a gloss for every listed word. Translate every line, in order."""


class OCRError(RuntimeError):
    pass


def _groq_vision(image_b64: str, mime: str) -> dict:
    errors = []
    for model in GROQ_VISION_MODELS:
        started = time.perf_counter()
        body = {"model": model, "temperature": 0,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": OCR_PROMPT},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_b64}"}},
                ]}]}
        try:
            r = httpx.post(GROQ_CHAT_URL, json=body, timeout=60.0,
                           headers={"Authorization": f"Bearer {settings.groq_api_key}"})
        except httpx.HTTPError as e:
            _record(f"groq-vision:{model}", type(e).__name__, started)
            errors.append(f"{model}: {type(e).__name__}")
            continue
        _record(f"groq-vision:{model}", r.status_code, started)
        if r.status_code != 200:
            errors.append(f"{model}: {r.status_code}")
            continue
        try:
            return parse_json(r.json()["choices"][0]["message"]["content"] or "")
        except (KeyError, IndexError, LLMError):
            errors.append(f"{model}: unreadable answer")
    raise OCRError("; ".join(errors))


def _gemini_vision(image_b64: str, mime: str) -> dict:
    body = {"contents": [{"role": "user", "parts": [
        {"inline_data": {"mime_type": mime, "data": image_b64}}, {"text": OCR_PROMPT}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}
    errors = []
    for model in candidate_models():
        started = time.perf_counter()
        try:
            r = httpx.post(GEMINI_URL.format(model=model), json=body, timeout=60.0,
                           headers={"x-goog-api-key": settings.gemini_api_key})
        except httpx.HTTPError as e:
            _record(f"gemini-vision:{model}", type(e).__name__, started)
            errors.append(f"{model}: {type(e).__name__}")
            continue
        _record(f"gemini-vision:{model}", r.status_code, started)
        if r.status_code == 200:
            return parse_json(response_text(r.json()))
        errors.append(f"{model}: {r.status_code}")
        if r.status_code in (402, 403):
            break  # billing problem: same for every model
    raise OCRError("; ".join(errors))


def read_bubbles(image_bytes: bytes, mime: str = "image/jpeg") -> list[str]:
    """Return the Korean lines in reading order."""
    b64 = base64.b64encode(image_bytes).decode()
    errors = []
    for provider in (_groq_vision if settings.groq_api_key else None,
                     _gemini_vision if settings.gemini_api_key else None):
        if provider is None:
            continue
        try:
            out = provider(b64, mime)
            bubbles = out.get("bubbles") if isinstance(out, dict) else None
            if not isinstance(bubbles, list):
                raise OCRError("no bubbles list")
            lines = []
            for b in bubbles:
                text = (b.get("text") if isinstance(b, dict) else str(b)) or ""
                text = " ".join(text.split())
                if normalize(text):  # keep only lines with Hangul
                    lines.append(text)
            return lines
        except OCRError as e:
            errors.append(str(e))
    raise OCRError("Couldn't read this image right now. " + " | ".join(errors)[:300])


def analyze_line(text: str, known: set[str]) -> dict:
    """Split a line into words (spaced chunks), each with its morphemes and
    whether its content stems are known."""
    words = []
    for chunk in text.split():
        toks = [t for t in nlp.tokenize(chunk) if not t.tag.startswith("S")]
        content = [t.lemma for t in toks if t.tag in nlp.CONTENT_TAGS]
        new = [w for w in content if w not in known]
        words.append({"text": chunk, "lemmas": content, "new": new,
                      "parts": [{"form": t.form, "tag": t.tag} for t in toks]})
    return {"text": text, "words": words}


def read_panel(image_bytes: bytes, mime: str, known: set[str], level_desc: str, llm) -> dict:
    lines = read_bubbles(image_bytes, mime)
    analyzed = [analyze_line(t, known) for t in lines]
    content = [w for line in analyzed for word in line["words"] for w in word["lemmas"]]
    new_words = sorted({w for line in analyzed for word in line["words"] for w in word["new"]})
    known_ratio = (1 - sum(1 for w in content if w not in known) / len(content)) if content else None

    glosses, translations = {}, []
    if lines:
        try:
            out = llm.json(GLOSS_PROMPT.format(
                level=level_desc,
                lines="\n".join(f"{i}. {t}" for i, t in enumerate(lines)),
                words=", ".join(new_words) or "(none)"), temperature=0.2)
            glosses = {str(k): str(v) for k, v in (out.get("glosses") or {}).items()}
            translations = [str(t) for t in (out.get("translations") or [])]
        except LLMError:
            pass  # still show the Korean and the known/new marking
    for i, line in enumerate(analyzed):
        line["translation"] = translations[i] if i < len(translations) else ""
        for word in line["words"]:
            word["glosses"] = {w: glosses.get(w, "") for w in word["new"]}
            # Independent check from the learners' dictionary, when a key is set.
            word["dictionary"] = krdict.check(word["new"])
            for w, hit in word["dictionary"].items():
                if not word["glosses"][w] and hit["meanings"]:
                    word["glosses"][w] = "; ".join(hit["meanings"][:2])

    if known_ratio is None:
        verdict = "No Korean words found."
    elif known_ratio >= 0.95:
        verdict = "Easy: you know almost everything here."
    elif known_ratio >= 0.85:
        verdict = "A good level for you: a few new words."
    elif known_ratio >= 0.7:
        verdict = "A stretch: lots of new words, take it slowly."
    else:
        verdict = "Hard for now: try an easier episode, or save a few words."
    return {"lines": analyzed, "known_ratio": None if known_ratio is None else round(known_ratio, 2),
            "new_words": new_words, "verdict": verdict}


def cer(reference: str, hypothesis: str) -> float:
    """Character error rate on Hangul only (spacing/punctuation ignored):
    used to measure OCR accuracy against hand-typed panels."""
    ref, hyp = normalize(reference), normalize(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h))
        prev = cur
    return prev[-1] / len(ref)
