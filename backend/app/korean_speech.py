"""Scoring spoken Korean against a target sentence ("say it back").

Pipeline: speech -> Whisper (Korean) -> Hangul text -> compare with the target.

Every Hangul syllable is built from 2-3 letters (jamo): an initial consonant,
a vowel, and an optional final consonant (batchim). 먹 = ㅁ + ㅓ + ㄱ.
We align the two sentences syllable by syllable (edit distance), and when two
syllables differ we compare their jamo, so "almost right" (먹 vs 멕) costs less
than "completely wrong" (먹 vs 사). That gives a fair score and lets us name the
exact problem: vowel ㅓ/ㅗ, plain/tense/aspirated consonants, a dropped batchim...

Honest limitation (stated in the app and docs): this measures whether a speech
recognizer understood you as saying the right thing. It is intelligibility,
not native-like accent, and recognizers sometimes "autocorrect" small slips.
"""
from __future__ import annotations


CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
JONG = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ",
        "ㄿ", "ㅀ", "ㅁ", "ㅂ", "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]

# Consonant families: plain / tense / aspirated sound alike to new learners.
FAMILIES = [set("ㄱㄲㅋ"), set("ㄷㄸㅌ"), set("ㅂㅃㅍ"), set("ㅈㅉㅊ"), set("ㅅㅆ")]
# Vowel pairs that are merged in everyday Seoul speech: not counted as errors.
MERGED_VOWELS = [{"ㅐ", "ㅔ"}, {"ㅒ", "ㅖ"}, {"ㅙ", "ㅞ", "ㅚ"}]

VOWEL_TIPS = {
    frozenset("ㅓㅗ"): "ㅓ (eo) is an open 'aw' with relaxed lips; ㅗ (o) is rounded, like 'oh'.",
    frozenset("ㅡㅜ"): "ㅡ (eu) keeps lips flat, like a smile; ㅜ (u) rounds the lips, like 'oo'.",
    frozenset("ㅕㅛ"): "ㅕ (yeo) is 'yaw' with open lips; ㅛ (yo) is a rounded 'yo'.",
    frozenset("ㅓㅏ"): "ㅓ (eo) is further back and darker than ㅏ (a, like 'ah').",
}
CONSONANT_TIP = ("Plain vs tense vs aspirated: plain (ㄱ ㄷ ㅂ ㅈ ㅅ) is soft, tense "
                 "(ㄲ ㄸ ㅃ ㅉ ㅆ) is tight with no breath, aspirated (ㅋ ㅌ ㅍ ㅊ) has a "
                 "strong puff of air.")


def is_hangul_syllable(ch: str) -> bool:
    return "가" <= ch <= "힣"


def decompose(ch: str) -> tuple[str, str, str]:
    code = ord(ch) - 0xAC00
    return CHO[code // 588], JUNG[(code % 588) // 28], JONG[code % 28]


def normalize(text: str) -> str:
    """Keep only Hangul syllables (drop spaces, punctuation, Latin, digits)."""
    return "".join(ch for ch in text if is_hangul_syllable(ch))


def _same_vowel(a: str, b: str) -> bool:
    return a == b or any(a in g and b in g for g in MERGED_VOWELS)


def syllable_cost(t: str, h: str) -> float:
    """0 = same, 1 = completely different. Each jamo slot is a third."""
    tc, tv, tf = decompose(t)
    hc, hv, hf = decompose(h)
    cost = 0.0
    if tc != hc:
        cost += 1 / 6 if any(tc in f and hc in f for f in FAMILIES) else 1 / 3
    if not _same_vowel(tv, hv):
        cost += 1 / 3
    if tf != hf:
        cost += 1 / 6 if (tf and hf) else 1 / 3
    return cost


def align(target: str, heard: str) -> list[dict]:
    """Syllable alignment (weighted edit distance with backtrace)."""
    n, m = len(target), len(heard)
    d = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        d[i][0] = float(i)
    for j in range(1, m + 1):
        d[0][j] = float(j)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1,
                          d[i - 1][j - 1] + syllable_cost(target[i - 1], heard[j - 1]))
    ops, i, j = [], n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and abs(d[i][j] - (d[i - 1][j - 1] + syllable_cost(target[i - 1], heard[j - 1]))) < 1e-9:
            c = syllable_cost(target[i - 1], heard[j - 1])
            ops.append({"op": "match" if c == 0 else "sub", "target": target[i - 1],
                        "heard": heard[j - 1], "cost": round(c, 3)})
            i, j = i - 1, j - 1
        elif i > 0 and abs(d[i][j] - (d[i - 1][j] + 1)) < 1e-9:
            ops.append({"op": "missing", "target": target[i - 1], "heard": "", "cost": 1.0})
            i -= 1
        else:
            ops.append({"op": "extra", "target": "", "heard": heard[j - 1], "cost": 1.0})
            j -= 1
    return list(reversed(ops))


def hint_for(op: dict) -> str | None:
    if op["op"] == "missing":
        return f"“{op['target']}” was not heard. Say every syllable, even at the end."
    if op["op"] == "extra":
        return None
    if op["op"] != "sub":
        return None
    tc, tv, tf = decompose(op["target"])
    hc, hv, hf = decompose(op["heard"])
    if tv != hv and not _same_vowel(tv, hv):
        tip = VOWEL_TIPS.get(frozenset((tv, hv)))
        return f"{op['target']}: vowel {tv} came out as {hv}." + (f" {tip}" if tip else "")
    if tc != hc:
        if any(tc in f and hc in f for f in FAMILIES):
            return f"{op['target']}: {tc} came out as {hc}. {CONSONANT_TIP}"
        return f"{op['target']}: first sound {tc} came out as {hc}."
    if tf != hf:
        if not hf:
            return f"{op['target']}: the final {tf} (batchim) was dropped."
        return f"{op['target']}: the final {tf} came out as {hf}."
    return None


def score(target_text: str, heard_text: str) -> dict:
    target, heard = normalize(target_text), normalize(heard_text)
    if not target:
        return {"score": None, "error": "The target has no Korean to compare."}
    ops = align(target, heard)
    cost = sum(o["cost"] for o in ops)
    pct = max(0.0, 1 - cost / len(target)) * 100
    exact = sum(1 for o in ops if o["op"] == "match")
    hints = []
    for o in ops:
        h = hint_for(o)
        if h and h not in hints:
            hints.append(h)
    return {
        "score": round(pct),
        "syllables_exact": exact,
        "syllables_total": len(target),
        "alignment": ops,
        "hints": hints[:4],
        "heard": heard_text.strip(),
        "verdict": ("Clear and correct" if pct >= 90 else "Nearly there" if pct >= 70
                    else "Understood in parts" if pct >= 40 else "Try again slowly"),
    }


