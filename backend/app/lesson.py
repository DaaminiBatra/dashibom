"""Moment -> Korean lesson, produced by a small self-checking agent.

Loop (at most MAX_REVISIONS revisions):
  1. DRAFT   the LLM writes a natural Korean version of the learner's moment
             at the right speech level for the relationship.
  2. CHECK   tools verify the draft:
               - the Korean analyser (MeCab-ko) detects the actual speech level from the final ending
               - the analyser lists content words; words the learner has never seen
                 are counted against a "new words" budget
             - if a dictionary key is set, each new word is looked up in the
               Korean learners' dictionary (krdict); a word that isn't a real
               headword is sent back as a likely typo or made-up form
  3. REVISE  if a check fails, the LLM gets the specific problems and rewrites.

Every step is recorded in `agent_trace`, so we can measure how often the
first draft fails and how often revision fixes it (single call vs agent).
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Callable, Protocol

from . import korean_nlp as nlp

MAX_REVISIONS = 2
# A soft budget: only very word-heavy sentences are sent back. The analyser's
# "known words" list is small (the rust-check bank + your cards), so common words
# it hasn't seen yet must never force the tutor to change your meaning.
MAX_NEW_WORDS = 4


class JSONModel(Protocol):
    def json(self, prompt: str, temperature: float = ...) -> dict: ...


@dataclass
class Tools:
    detect_politeness: Callable[[str], str | None] = nlp.detect_politeness
    content_lemmas: Callable[[str], list[str]] = nlp.content_lemmas
    breakdown: Callable[[str], list[dict]] = nlp.breakdown
    # word -> {"found", "meanings", ...} or None when the dictionary isn't available
    dictionary: Callable[[str], dict | None] = lambda word: None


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
    chosen_step: int = 0
    dictionary: dict = field(default_factory=dict)  # new word -> krdict entry, when checked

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
- Keep EXACTLY the learner's meaning: every person, object, time and detail they mentioned.
- Prefer simple, common words; some words they know: {", ".join(known_sample[:60])}.
- Never drop or change information just to avoid a new word.
{LESSON_SCHEMA}"""


def revise_prompt(previous: dict, problems: list[str], target: str, moment: str = "") -> str:
    return f"""The learner originally said: "{moment}"
Your previous Korean version was:
{previous.get("korean")}
It has these problems:
- """ + "\n- ".join(problems) + f"""
Rewrite it to fix every problem. Speech level must be {nlp.POLITENESS_LABELS[target]}.
Keep the full original meaning: do not drop details to avoid new words.
{LESSON_SCHEMA}"""


def fit_to_sentence(hit: dict, english: str) -> dict:
    """Dictionaries list every sense (연기 = postponement / smoke / acting).
    Put the senses that appear in this lesson's English first, and say whether
    any sense matched: that is a cheap check that the tutor used the word in
    a real dictionary meaning."""
    words = set(re.findall(r"[a-z]+", english))
    stems = {w[:5] for w in words if len(w) > 3}

    def matches(meaning: str) -> bool:
        return any(t in words or (len(t) > 3 and t[:5] in stems)
                   for t in re.findall(r"[a-z]+", meaning.lower()) if t not in STOP)

    ordered = sorted(hit.get("meanings", []), key=lambda m: not matches(m))
    return {**hit, "meanings": ordered, "matched": bool(ordered) and matches(ordered[0])}


STOP = {"a", "an", "the", "to", "of", "be", "is", "and", "or", "in", "on", "for", "with", "by", "do"}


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
            f"Many possibly-new words ({', '.join(new_words)}); where an equally clear, "
            f"simpler common word exists, use it, but keep every detail of the meaning.")
    missing = [w for w in new_words if (hit := tools.dictionary(w)) is not None and not hit["found"]]
    if missing:
        problems.append(
            f"Not found in the Korean learners' dictionary: {', '.join(missing)}. "
            f"Check the spelling and use the standard dictionary form of each word "
            f"(names of people and places are fine).")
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

    attempts = []  # (draft, problems, detected, new_words)
    for attempt in range(MAX_REVISIONS + 1):
        korean = str(draft.get("korean", ""))
        problems, detected, new_words = check_draft(korean, target, known_lemmas, tools)
        attempts.append((draft, problems, detected, new_words))
        trace.append({"step": attempt, "action": "draft" if attempt == 0 else "revise",
                      "korean": korean, "detected_politeness": detected,
                      "new_words": new_words, "problems": problems,
                      "llm_ms": llm_ms[-1]})
        if not problems or attempt == MAX_REVISIONS:
            break
        t0 = time.perf_counter()
        draft = llm.json(revise_prompt(draft, problems, target, moment), temperature=0.2)
        llm_ms.append(round((time.perf_counter() - t0) * 1000))

    # Keep the best attempt, not just the last: right speech level first, then fewest
    # problems, then the EARLIEST (closest to the learner's original meaning).
    best = min(range(len(attempts)),
               key=lambda i: (attempts[i][2] != target, len(attempts[i][1]), i))
    draft, problems, detected, new_words = attempts[best]
    korean = str(draft.get("korean", ""))
    parts = draft.get("parts")
    parts = [{"korean": str(p.get("korean", "")), "meaning": str(p.get("meaning", ""))}
             for p in parts if isinstance(p, dict)] if isinstance(parts, list) else []
    english = " ".join([str(draft.get("meaning", ""))] + [str(p.get("meaning", "")) for p in parts]).lower()
    dictionary = {w: fit_to_sentence(hit, english)
                  for w in new_words if (hit := tools.dictionary(w)) is not None}
    return Lesson(
        dictionary=dictionary,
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
        chosen_step=best,
    )
