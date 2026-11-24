"""Thin client for the Gemini API that returns parsed JSON."""
from __future__ import annotations

import json
import re
import time
from collections import deque

import httpx

from .config import settings

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class LLMError(RuntimeError):
    pass


# Tried in order. A 404 means the model name was retired, so the next one is tried.
# "-latest" aliases are kept current by Google, so they survive model retirements.
# Order chosen from live measurements on the free tier (Nov 2026): the lite model
# answered in ~1 s while the bigger models were often overloaded (503) or took 25-40 s.
# Every lesson is still verified by the agent's checks, so the fast model is safe.
FALLBACK_MODELS = ["gemini-flash-lite-latest", "gemini-flash-latest", "gemini-3.5-flash"]
COOLDOWN_SECONDS = 300  # skip a model this long after it was overloaded or timed out
_cooldown_until: dict[str, float] = {}
_no_thinking_config: set[str] = set()  # models that rejected the thinking setting


def candidate_models(preferred: str | None = None) -> list[str]:
    out = []
    for m in [preferred or settings.gemini_model, *FALLBACK_MODELS]:
        if m and m not in out:
            out.append(m)
    now = time.time()
    healthy = [m for m in out if _cooldown_until.get(m, 0) <= now]
    # Models that recently failed go last instead of disappearing.
    return healthy + [m for m in out if m not in healthy]


def _cool_down(model: str) -> None:
    _cooldown_until[model] = time.time() + COOLDOWN_SECONDS


RETRYABLE = {429, 500, 502, 503, 504}

# Recent calls, for /health/ai and the server logs: (time, model, status, ms)
RECENT_CALLS: deque = deque(maxlen=30)


def _record(model: str, status, started: float) -> None:
    ms = round((time.perf_counter() - started) * 1000)
    RECENT_CALLS.append({"at": time.strftime("%H:%M:%S"), "model": model,
                         "status": status, "ms": ms})
    print(f"[gemini] {model} -> {status} in {ms} ms", flush=True)


def generate(body: dict, api_key: str, preferred: str | None = None,
             timeout: float = 20.0, rounds: int = 2) -> dict:
    """POST generateContent with fallbacks.

    * 404 (model retired)            -> try the next model name
    * 429/5xx (overloaded, rate cap) -> try the next model, then a second round
                                        after a short pause
    * network timeout                 -> treated like an overload
    """
    errors = []
    for attempt in range(rounds):
        if attempt:
            time.sleep(2.0 * attempt)
        for model in candidate_models(preferred):
            started = time.perf_counter()
            send = body
            if model in _no_thinking_config and "thinkingConfig" in body.get("generationConfig", {}):
                send = {**body, "generationConfig": {k: v for k, v in body["generationConfig"].items()
                                                     if k != "thinkingConfig"}}
            try:
                r = httpx.post(GEMINI_URL.format(model=model), json=send,
                               headers={"x-goog-api-key": api_key}, timeout=timeout)
            except httpx.HTTPError as e:
                _record(model, type(e).__name__, started)
                _cool_down(model)
                errors.append(f"{model}: {type(e).__name__}")
                continue
            _record(model, r.status_code, started)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 400 and "thinking" in r.text.lower() and \
                    "thinkingConfig" in send.get("generationConfig", {}):
                # This model doesn't accept the thinking setting: drop it, remember, retry.
                _no_thinking_config.add(model)
                send = {**body, "generationConfig": {
                    k: v for k, v in body["generationConfig"].items() if k != "thinkingConfig"}}
                r = httpx.post(GEMINI_URL.format(model=model), json=send,
                               headers={"x-goog-api-key": api_key}, timeout=timeout)
                if r.status_code == 200:
                    return r.json()
            if r.status_code == 404 or r.status_code in RETRYABLE:
                _cool_down(model)
                errors.append(f"{model}: {r.status_code}")
                continue
            if r.status_code in (402, 403):
                # Billing/permission problem: the same for every Gemini model, so stop now
                # and pause Gemini so the next requests go straight to the backup provider.
                for m in candidate_models(preferred):
                    _cool_down(m)
                raise LLMError(f"Gemini billing/permission error {r.status_code}: {r.text[:200]}")
            raise LLMError(f"Gemini error {r.status_code} ({model}): {r.text[:300]}")
    raise LLMError("The AI tutor is busy right now (" + ", ".join(errors[-4:]) + "). Try again in a minute.")


GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]


def groq_json(prompt: str, temperature: float = 0.4, timeout: float = 30.0) -> dict:
    """Backup provider: open models on Groq, JSON mode."""
    if not settings.groq_api_key:
        raise LLMError("No backup AI provider configured (GROQ_API_KEY)")
    errors = []
    for model in GROQ_MODELS:
        started = time.perf_counter()
        try:
            r = httpx.post(GROQ_CHAT_URL, headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                           json={"model": model, "temperature": temperature,
                                 "response_format": {"type": "json_object"},
                                 "reasoning_effort": "low",
                                 "messages": [
                                     {"role": "system", "content": "Reply with one JSON object only."},
                                     {"role": "user", "content": prompt}]},
                           timeout=timeout)
        except httpx.HTTPError as e:
            _record(f"groq:{model}", type(e).__name__, started)
            errors.append(f"{model}: {type(e).__name__}")
            continue
        _record(f"groq:{model}", r.status_code, started)
        if r.status_code == 200:
            try:
                return parse_json(r.json()["choices"][0]["message"]["content"] or "")
            except (KeyError, IndexError, LLMError) as e:
                errors.append(f"{model}: bad output")
                continue
        errors.append(f"{model}: {r.status_code}")
    raise LLMError("Backup AI provider failed (" + ", ".join(errors) + ")")


class GeminiClient:
    def __init__(self, api_key: str | None = None, model: str | None = None,
                 timeout: float = 20.0):
        self.api_key = api_key or settings.gemini_api_key
        self.model = model or settings.gemini_model
        self.timeout = timeout

    def json(self, prompt: str, temperature: float = 0.4) -> dict:
        if not self.api_key:
            return groq_json(prompt, temperature)
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json",
                                 "temperature": temperature,
                                 # Short tasks: little "thinking" = much faster answers.
                                 "thinkingConfig": {"thinkingLevel": "low"}},
        }
        all_paused = all(_cooldown_until.get(m, 0) > time.time()
                         for m in candidate_models(self.model))
        if all_paused and settings.groq_api_key:
            return groq_json(prompt, temperature)  # skip Gemini while it's down
        try:
            data = generate(body, self.api_key, self.model, self.timeout)
            return parse_json(response_text(data))
        except LLMError as gemini_error:
            if not settings.groq_api_key:
                raise
            print(f"[llm] Gemini unavailable, using Groq: {str(gemini_error)[:120]}", flush=True)
            return groq_json(prompt, temperature)


def response_text(data: dict) -> str:
    """Join the text parts of the first candidate (skipping any 'thought' parts)."""
    try:
        parts = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError) as e:
        raise LLMError(f"Unexpected Gemini response: {str(data)[:300]}") from e
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text.strip():
        raise LLMError("Gemini returned an empty answer")
    return text


def parse_json(text: str) -> dict:
    """Parse a model's JSON answer, tolerating ```fences```, <think> blocks and
    short text around the object (reasoning and vision models add these)."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                pass
        raise LLMError(f"Model did not return valid JSON: {text[:200]}")
