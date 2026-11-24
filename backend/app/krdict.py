"""Dictionary check against the National Institute of Korean Language's
learners' dictionary (한국어기초사전, krdict.korean.go.kr open API).

The LLM tutor and the webtoon reader both produce Korean words and English
meanings. This module gives an independent, non-LLM check: does the word
exist as a dictionary headword, and what does the dictionary say it means?

Optional: with no KRDICT_API_KEY every lookup returns None ("not checked"),
and nothing else in the app changes.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
import httpx

from .config import settings

SEARCH_URL = "https://krdict.korean.go.kr/api/search"
TIMEOUT = 4.0


def available() -> bool:
    return bool(settings.krdict_api_key)


def parse(xml_text: str, word: str) -> dict:
    """Pull exact-headword matches and their English translations from the
    API's XML. Homographs (e.g. 배 boat / pear / belly) are all kept."""
    root = ET.fromstring(xml_text)
    if root.tag == "error" or root.find("error_code") is not None:
        raise ValueError(root.findtext("message") or "krdict error")
    meanings, level = [], None
    for item in root.iter("item"):
        if (item.findtext("word") or "").strip() != word:
            continue
        level = level or (item.findtext("word_grade") or "").strip() or None
        for sense in item.iter("sense"):
            tr = sense.find("translation")
            en = (tr.findtext("trans_word") if tr is not None else "") or ""
            en = en.strip().rstrip(";")
            if en and en not in meanings:
                meanings.append(en)
    return {"found": bool(meanings) or any(
                (i.findtext("word") or "").strip() == word for i in root.iter("item")),
            "meanings": meanings[:4], "level": level}


_CACHE: dict[str, dict] = {}  # successes only; a timeout is retried next time


def _lookup(word: str) -> dict | None:
    try:
        r = httpx.get(SEARCH_URL, params={
            "key": settings.krdict_api_key, "q": word, "part": "word", "sort": "dict",
            "num": 10, "translated": "y", "trans_lang": 1, "advanced": "y", "method": "exact",
        }, timeout=TIMEOUT)
        if r.status_code != 200:
            return None
        return parse(r.text, word)
    except (httpx.HTTPError, ET.ParseError, ValueError):
        return None


def lookup(word: str) -> dict | None:
    """{"found": bool, "meanings": [...], "level": "초급"|...} or None if unchecked."""
    word = word.strip()
    if not word or not available():
        return None
    if word not in _CACHE:
        hit = _lookup(word)
        if hit is None:
            return None
        if len(_CACHE) > 5000:
            _CACHE.clear()
        _CACHE[word] = hit
    return _CACHE[word]


def check(words: list[str]) -> dict[str, dict]:
    """Look up several words; words that couldn't be checked are left out."""
    out = {}
    for w in words:
        hit = lookup(w)
        if hit is not None:
            out[w] = hit
    return out
