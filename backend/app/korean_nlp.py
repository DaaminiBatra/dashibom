"""Korean analysis with Kiwi: split sentences into stems and grammar endings,
detect the speech level (politeness), and find content words.

Korean stacks grammar onto words (먹었어요 = 먹 + 었 + 어요). Treating a
spaced chunk as a "word", as many reading apps do, means 먹었어요 and 먹고
look unrelated. Working at the morpheme level lets Dashibom know that a
learner who knows 먹다 only needs the new ending.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

CONTENT_TAGS = {"NNG", "NNP", "VV", "VA", "MAG"}
VERB_TAGS = {"VV", "VA"}

# Speech levels Dashibom teaches, mapped from who you were talking to.
POLITENESS_BY_RELATIONSHIP = {
    "manager": "formal",      # 합쇼체: -(스)ㅂ니다
    "stranger": "polite",     # 해요체: -아요/어요
    "colleague": "polite",
    "family_elder": "polite",
    "friend": "casual",       # 반말: -아/어
    "sibling": "casual",
    "self": "casual",
}
POLITENESS_LABELS = {
    "formal": "Formal polite (합쇼체, -습니다)",
    "polite": "Polite (해요체, -요)",
    "casual": "Casual (반말)",
}


@dataclass
class Token:
    form: str
    tag: str
    lemma: str


@lru_cache(maxsize=1)
def _kiwi():
    from kiwipiepy import Kiwi  # imported lazily: it loads a model
    return Kiwi()


def tokenize(text: str) -> list[Token]:
    out = []
    for t in _kiwi().tokenize(text):
        lemma = t.form + "다" if t.tag in VERB_TAGS else t.form
        out.append(Token(t.form, t.tag, lemma))
    return out


def content_lemmas(text: str) -> list[str]:
    return [t.lemma for t in tokenize(text) if t.tag in CONTENT_TAGS]


def final_endings(text: str) -> list[str]:
    return [t.form for t in tokenize(text) if t.tag == "EF"]


def detect_politeness(text: str) -> str | None:
    """Classify a sentence by its final ending: formal / polite / casual."""
    endings = final_endings(text)
    if not endings:
        return None
    last = endings[-1]
    if last.endswith(("니다", "니까", "십시오", "읍시다")):
        return "formal"
    if last.endswith("요"):
        return "polite"
    return "casual"


def breakdown(text: str) -> list[dict]:
    """Morpheme list for display: [{form, tag, lemma}]"""
    return [{"form": t.form, "tag": t.tag, "lemma": t.lemma}
            for t in tokenize(text) if not t.tag.startswith("S")]
