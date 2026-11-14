"""Moment -> Korean lesson, produced by a small self-checking agent.

Loop (at most MAX_REVISIONS revisions):
  1. DRAFT   the LLM writes a natural Korean version of the learner's moment
             at the right speech level for the relationship.
  2. CHECK   tools verify the draft:
               - the Korean analyser (MeCab-ko) detects the actual speech level from the final ending
               - the analyser lists content words; words the learner has never seen
                 are counted against a "new words" budget
  3. REVISE  if a check fails, the LLM gets the specific problems and rewrites.

Every step is recorded in `agent_trace`, so we can measure how often the
first draft fails and how often revision fixes it (single call vs agent).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Protocol

from . import korean_nlp as nlp

MAX_REVISIONS = 2
MAX_NEW_WORDS = 2


class JSONModel(Protocol):
    def json(self, prompt: str, temperature: float = ...) -> dict: ...


@dataclass
class Tools:
    detect_politeness: Callable[[str], str | None] = nlp.detect_politeness
    content_lemmas: Callable[[str], list[str]] = nlp.content_lemmas
    breakdown: Callable[[str], list[dict]] = nlp.breakdown


@dataclass
class Lesson:
    korean: str
    romanization: str
    meaning: str
    politeness: str
    target_politeness: str
    parts: list[dict]
    new_words: list[str]
    mnemonic: str
    note: str
    checks_passed: bool
    agent_trace: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return self.__dict__.copy()


LESSON_SCHEMA = """Return JSON only, with exactly these keys:
{
  "korean": "the Korean sentence",
  "romanization": "Revised Romanization of the sentence",
  "meaning": "natural English meaning",
  "parts": [{"korean": "chunk", "meaning": "what this chunk means or does"}],
  "mnemonic": "ONE short memory hook for the hardest new word: break the word into sound-parts and link them to its meaning; English if possible, Hinglish if it helps",
  "note": "one sentence on the grammar or politeness choice"
}"""


def draft_prompt(moment: str, relationship: str, target: str, level_desc: str,
                 known_sample: list[str]) -> str:
    return f"""You are a Korean tutor for an Indian learner returning to Korean after a break.
Their level: {level_desc}.
They said this in real life (it may be English, Hindi, or Hinglish):
"{moment}"
They were talking to: {relationship}.

Write how they could naturally say it in Korean.
Rules:
- Speech level MUST be: {nlp.POLITENESS_LABELS[target]}.
- Keep it to one or two short sentences.
- Prefer words the learner already knows. Some known words: {", ".join(known_sample[:60])}.
- Use at most {MAX_NEW_WORDS} words that are likely new at their level.
{LESSON_SCHEMA}"""


def revise_prompt(previous: dict, problems: list[str], target: str) -> str:
    return f"""Your previous Korean version was:
{previous.get("korean")}
It has these problems:
- """ + "\n- ".join(problems) + f"""
Rewrite it to fix every problem. Speech level must be {nlp.POLITENESS_LABELS[target]}.
{LESSON_SCHEMA}"""


def check_draft(korean: str, target: str, known_lemmas: set[str],
                tools: Tools) -> tuple[list[str], str | None, list[str]]:
    problems = []
    detected = tools.detect_politeness(korean)
    if detected != target:
        problems.append(
            f"The speech level is {detected or 'unclear'} but must be "
            f"{nlp.POLITENESS_LABELS[target]}; change the sentence ending.")
    lemmas = tools.content_lemmas(korean)
    new_words = sorted({w for w in lemmas if w not in known_lemmas})
    if len(new_words) > MAX_NEW_WORDS:
        problems.append(
            f"Too many likely-new words ({', '.join(new_words)}); keep at most "
            f"{MAX_NEW_WORDS} and replace the rest with simpler common words.")
    if not korean.strip():
        problems.append("The Korean sentence is empty.")
    return problems, detected, new_words


def build_lesson(moment: str, relationship: str, known_lemmas: set[str],
                 level_desc: str, llm: JSONModel, tools: Tools | None = None) -> Lesson:
    tools = tools or Tools()
    target = nlp.POLITENESS_BY_RELATIONSHIP.get(relationship, "polite")
    trace: list[dict] = []
    known_sample = sorted(known_lemmas)
    t0 = time.perf_counter()
    draft = llm.json(draft_prompt(moment, relationship, target, level_desc, known_sample))
    llm_ms = [round((time.perf_counter() - t0) * 1000)]

    for attempt in range(MAX_REVISIONS + 1):
        korean = str(draft.get("korean", ""))
        problems, detected, new_words = check_draft(korean, target, known_lemmas, tools)
        trace.append({"step": attempt, "action": "draft" if attempt == 0 else "revise",
                      "korean": korean, "detected_politeness": detected,
                      "new_words": new_words, "problems": problems,
                      "llm_ms": llm_ms[-1]})
        if not problems or attempt == MAX_REVISIONS:
            break
        t0 = time.perf_counter()
        draft = llm.json(revise_prompt(draft, problems, target), temperature=0.2)
        llm_ms.append(round((time.perf_counter() - t0) * 1000))

    parts = draft.get("parts")
    parts = [{"korean": str(p.get("korean", "")), "meaning": str(p.get("meaning", ""))}
             for p in parts if isinstance(p, dict)] if isinstance(parts, list) else []
    return Lesson(
        korean=korean,
        romanization=str(draft.get("romanization", "")),
        meaning=str(draft.get("meaning", "")),
        politeness=detected or "unknown",
        target_politeness=target,
        parts=parts,
        new_words=new_words,
        mnemonic=str(draft.get("mnemonic", "")),
        note=str(draft.get("note", "")),
        checks_passed=not problems,
        agent_trace=trace,
    )
