"""'Try it in Korean': check a learner's own Korean (spoken or typed).

Agent loop, like the lesson tutor:
  1. The LLM reads the learner's sentence (from speech recognition or typing),
     what they meant to say, and who they were talking to, and returns
     a correction, a natural version, and a list of errors.
  2. Tools verify it: the Korean analyser detects the speech level of the
     learner's sentence and of the LLM's correction.
       - If the learner used the wrong speech level, that error is added even
         when the LLM missed it.
       - If the LLM's correction itself has the wrong speech level, it is sent
         back once to fix it.
"""
from __future__ import annotations

from . import korean_nlp as nlp
from .lesson import Tools

RESULT_SCHEMA = """Return JSON only:
{
  "understood_as": "what the sentence means in English, as a Korean listener would understand it",
  "is_correct": true or false,
  "corrected": "the learner's sentence with the smallest changes that make it correct and at the required speech level",
  "natural": "how a native speaker would naturally say it in this situation",
  "errors": [{"type": "grammar|particle|word|politeness|meaning", "wrong": "...", "fix": "...", "why": "one short sentence"}],
  "praise": "one specific thing they did well, max 12 words",
  "score": 0-100
}"""


def check_prompt(korean: str, relationship: str, target: str, meaning: str,
                 level_desc: str, spoken: bool) -> str:
    src = ("It came from speech recognition, so ignore spacing and punctuation."
           if spoken else "They typed it.")
    want = f'They wanted to say: "{meaning}".' if meaning.strip() else \
        "They did not say what they meant; judge the sentence as it is."
    return f"""You are a kind but precise Korean tutor for an Indian learner ({level_desc}).
The learner said this in Korean: "{korean}"
{src}
{want}
They were speaking to: {relationship}. Required speech level: {nlp.POLITENESS_LABELS[target]}.

Check grammar, particles, word choice, meaning and speech level.
Do not invent errors: if it is correct and natural, say so with an empty errors list.
Explanations must be short and simple, in English.
{RESULT_SCHEMA}"""


def fix_prompt(previous: dict, target: str) -> str:
    return f"""Your corrected sentence "{previous.get('corrected')}" does not use the required
speech level ({nlp.POLITENESS_LABELS[target]}). Rewrite "corrected" and "natural" so both end
with that speech level. Keep everything else the same.
{RESULT_SCHEMA}"""


def check_korean(korean: str, relationship: str, meaning: str, level_desc: str, llm,
                 spoken: bool = True, tools: Tools | None = None) -> dict:
    tools = tools or Tools()
    target = nlp.POLITENESS_BY_RELATIONSHIP.get(relationship, "polite")
    trace = []
    out = llm.json(check_prompt(korean, relationship, target, meaning, level_desc, spoken),
                   temperature=0.2)
    learner_level = tools.detect_politeness(korean)
    corrected_level = tools.detect_politeness(str(out.get("corrected", "")))
    trace.append({"step": 0, "action": "check", "learner_politeness": learner_level,
                  "corrected_politeness": corrected_level})
    if out.get("corrected") and corrected_level != target:
        out = llm.json(fix_prompt(out, target), temperature=0.1)
        corrected_level = tools.detect_politeness(str(out.get("corrected", "")))
        trace.append({"step": 1, "action": "fix_correction",
                      "corrected_politeness": corrected_level})

    errors = [e for e in (out.get("errors") or []) if isinstance(e, dict)]
    politeness_ok = learner_level == target
    if not politeness_ok and learner_level and not any(e.get("type") == "politeness" for e in errors):
        errors.append({"type": "politeness",
                       "wrong": nlp.POLITENESS_LABELS.get(learner_level, learner_level),
                       "fix": nlp.POLITENESS_LABELS[target],
                       "why": f"With {relationship.replace('_', ' ')} you need the "
                              f"{nlp.POLITENESS_LABELS[target].split(' (')[0].lower()} form.",
                       "added_by": "checker"})
    try:
        score = int(out.get("score", 0))
    except (TypeError, ValueError):
        score = 0
    score = max(0, min(100, score))
    if not politeness_ok:
        score = min(score, 80)  # right words, wrong register: not full marks
    return {
        "korean": korean,
        "understood_as": str(out.get("understood_as", "")),
        "is_correct": bool(out.get("is_correct")) and politeness_ok and not errors,
        "corrected": str(out.get("corrected", "")),
        "natural": str(out.get("natural", "")),
        "errors": errors[:6],
        "praise": str(out.get("praise", "")),
        "score": score,
        "target_politeness": target,
        "your_politeness": learner_level,
        "agent_trace": trace,
    }
