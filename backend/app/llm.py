"""Thin client for the Gemini API that returns parsed JSON."""
from __future__ import annotations

import json
import re

import httpx

from .config import settings

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class LLMError(RuntimeError):
    pass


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
        r = httpx.post(GEMINI_URL.format(model=self.model), json=body,
                       headers={"x-goog-api-key": self.api_key}, timeout=self.timeout)
        if r.status_code != 200:
            raise LLMError(f"Gemini error {r.status_code}: {r.text[:300]}")
        try:
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as e:
            raise LLMError(f"Unexpected Gemini response: {r.text[:300]}") from e
        return parse_json(text)


def parse_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError(f"Model did not return valid JSON: {text[:200]}") from e
