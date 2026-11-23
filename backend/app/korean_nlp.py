"""Korean analysis (MeCab-ko, or Kiwi as a fallback): split sentences into stems and grammar endings,
detect the speech level (politeness), and find content words.

Korean stacks grammar onto words (먹었어요 = 먹 + 었 + 어요). Treating a
spaced chunk as a "word", as many reading apps do, means 먹었어요 and 먹고
look unrelated. Working at the morpheme level lets Dashibom know that a
learner who knows 먹다 only needs the new ending.
"""
from __future__ import annotations

import os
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
def _analyzer():
    """MeCab (mecab-ko-dic) by default: ~30 MB of memory, so it fits a free
    512 MB server. Kiwi is a heavier fallback (~450 MB) if MeCab is missing."""
    if os.environ.get("KOREAN_ANALYZER", "mecab") == "mecab":
        try:
            from mecab import MeCab
            return "mecab", MeCab()
        except Exception:  # not installed / no wheel for this platform
            pass
    from kiwipiepy import Kiwi
    return "kiwi", Kiwi()


def analyzer_name() -> str:
    return _analyzer()[0]


def _morphemes(text: str) -> list[tuple[str, str]]:
    name, an = _analyzer()
    if name == "kiwi":
        return [(t.form, t.tag) for t in an.tokenize(text)]
    out = []
    for m in an.parse(text):
        expr = m.feature.expression
        if expr and "+" in m.pos:
            # e.g. 보내/VV/*+어/EC/*  ->  (보내, VV), (어, EC)
            for part in expr.split("+"):
                form, tag = part.split("/")[:2]
                out.append((form, tag))
        else:
            out.append((m.surface, m.pos.split("+")[0]))
    return out


def tokenize(text: str) -> list[Token]:
    morphs = _morphemes(text)
    out = []
    i = 0
    while i < len(morphs):
        form, tag = morphs[i]
        nxt = morphs[i + 1] if i + 1 < len(morphs) else ("", "")
        if tag == "XR" and nxt[1] in ("XSA", "XSV"):
            # 복잡 + 하 -> 복잡하다 (one adjective)
            out.append(Token(form + nxt[0], "VA", form + nxt[0] + "다"))
            i += 2
            continue
        lemma = form + "다" if tag in VERB_TAGS else form
        out.append(Token(form, tag, lemma))
        i += 1
    return out


def content_lemmas(text: str) -> list[str]:
    return [t.lemma for t in tokenize(text) if t.tag in CONTENT_TAGS]


def _with_final_punctuation(text: str) -> str:
    """Analysers read a sentence-final ending as a connector if the sentence
    has no full stop (읽어 -> EC instead of EF), so add one when it's missing."""
    t = text.strip()
    return t if not t or t[-1] in ".?!。…~" else t + "."


def final_endings(text: str) -> list[str]:
    toks = tokenize(_with_final_punctuation(text))
    endings = [t.form for t in toks if t.tag == "EF"]
    if not endings:
        # Fallback: the last ending of the sentence, whatever it was tagged.
        tail = [t for t in toks if not t.tag.startswith("S")]
        if tail and tail[-1].tag.startswith("E"):
            endings = [tail[-1].form]
    return endings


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
