"""Listening mode: from a few minutes of the learner's own speech, suggest
the lines worth turning into Korean.

Pipeline per chunk (the app sends ~20 s chunks while Listen is on):
  voiceprint.keep_my_speech  -> drop stretches that aren't the learner
  asr.transcribe             -> English / Hindi / Hinglish text
  suggest()                  -> LLM picks short, useful, self-contained lines
Nothing from a chunk is stored; only lines the learner approves become moments.
"""
from __future__ import annotations

from .llm import LLMError

RELATIONSHIPS = ["manager", "colleague", "stranger", "family_elder", "friend", "sibling", "self"]

SUGGEST_PROMPT = """You help a Korean learner turn things she actually said today into Korean practice.
Below is a transcript of HER OWN speech (English, Hindi or Hinglish; speech-to-text may have small errors).
Pick at most {max_items} lines worth learning in Korean:
- short (under 20 words), self-contained, everyday and reusable
- skip filler, half-sentences, names-only lines, and anything private (passwords, money details, health)
- keep her meaning; you may tidy grammar and translate Hindi to English
- guess who she was talking to: one of {relationships}

Transcript:
\"\"\"{transcript}\"\"\"

Return JSON only: {{"suggestions": [{{"text": "line in English", "relationship": "colleague", "why": "few words"}}]}}
Return {{"suggestions": []}} if nothing is worth learning."""


def suggest(transcript: str, llm, max_items: int = 3) -> list[dict]:
    transcript = " ".join(transcript.split())
    if len(transcript) < 8:
        return []
    try:
        out = llm.json(SUGGEST_PROMPT.format(max_items=max_items, transcript=transcript[:4000],
                                             relationships=", ".join(RELATIONSHIPS)), temperature=0.2)
    except LLMError:
        return []
    items = []
    for s in (out.get("suggestions") or [])[:10]:
        if not isinstance(s, dict):
            continue
        text = str(s.get("text", "")).strip()
        if not 2 <= len(text) <= 300:
            continue
        rel = s.get("relationship") if s.get("relationship") in RELATIONSHIPS else "friend"
        items.append({"text": text, "relationship": rel, "why": str(s.get("why", ""))[:80]})
    return items[:max_items]
