"""Thin client for the Gemini API that returns parsed JSON."""
from __future__ import annotations

import json
import re

import httpx

from .config import settings

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class LLMError(RuntimeError):
    pass


# Tried in order. A 404 means the model name was retired, so the next one is tried.
# "-latest" aliases are kept current by Google, so they survive model retirements.
FALLBACK_MODELS = ["gemini-flash-latest", "gemini-3.5-flash", "gemini-flash-lite-latest"]


def candidate_models(preferred: str | None = None) -> list[str]:
    out = []
    for m in [preferred or settings.gemini_model, *FALLBACK_MODELS]:
        if m and m not in out:
            out.append(m)
    return out


def generate(body: dict, api_key: str, preferred: str | None = None,
             timeout: float = 40.0) -> dict:
    """POST generateContent, falling back across model names on 404."""
    last = None
    for model in candidate_models(preferred):
        r = httpx.post(GEMINI_URL.format(model=model), json=body,
                       headers={"x-goog-api-key": api_key}, timeout=timeout)
        if r.status_code == 404:
            last = r
            continue
        if r.status_code != 200:
            raise LLMError(f"Gemini error {r.status_code} ({model}): {r.text[:300]}")
        return r.json()
    raise LLMError(f"No available Gemini model (last 404: {last.text[:200] if last else ''})")


class GeminiClient:
    def __init__(self, api_key: str | None = None, model: str | None = None,
                 timeout: float = 40.0):
        self.api_key = api_key or settings.gemini_api_key
        self.model = model or settings.gemini_model
        self.timeout = timeout

    def json(self, prompt: str, temperature: float = 0.4) -> dict:
        if not self.api_key:
            raise LLMError("GEMINI_API_KEY is not set")
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json",
                                 "temperature": temperature},
        }
        data = generate(body, self.api_key, self.model, self.timeout)
        return parse_json(response_text(data))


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
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError(f"Model did not return valid JSON: {text[:200]}") from e
