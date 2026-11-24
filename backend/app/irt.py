"""Rust check: a computerised adaptive test built on Item Response Theory.

Model: 3-parameter logistic (3PL)
    P(correct | theta) = c + (1 - c) / (1 + exp(-a * (theta - b)))
  theta : learner ability (what we estimate)
  b     : item difficulty (set from textbook level, later re-fitted from data)
  a     : discrimination
  c     : guessing floor (1/4 for four-option multiple choice)

Each step we
  1. update a posterior over theta on a grid (Bayesian, EAP estimate),
  2. pick the unasked item with maximum Fisher information at the current
     estimate (the item that teaches us most about this learner),
  3. stop when the estimate is precise enough or we hit the item cap.

This is the same family of method used by adaptive exams. About 20-30
questions estimate what a returning learner still knows out of the whole bank.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path

import numpy as np

GRID = np.linspace(-4, 4, 161)
PRIOR_SD = 1.5
GUESS = 0.25
MIN_ITEMS = 12
MAX_ITEMS = 30
TARGET_SE = 0.3
KNOWN_THRESHOLD = 0.7

# Textbook level -> default item difficulty on the theta scale.
LEVEL_DIFFICULTY = {1: -2.0, 2: -1.0, 3: 0.0, 4: 1.0}
LEVEL_NAMES = {1: "Sejong Korean 1", 2: "Sejong Korean 2", 3: "Sejong Korean 3",
               4: "Sejong Korean 4"}

BANK_PATH = Path(__file__).resolve().parent.parent / "data" / "item_bank.json"


@dataclass(frozen=True)
class Item:
    id: str
    kind: str        # "vocab" or "grammar"
    korean: str
    meaning: str
    level: int
    lesson: int = 0      # lesson number within the book (old Sejong Korean edition)
    title: str = ""      # lesson title, e.g. 위치
    category: str = ""   # vocabulary group within the lesson, e.g. 직업
    a: float = 1.2
    b: float | None = None
    c: float = GUESS

    @property
    def difficulty(self) -> float:
        return self.b if self.b is not None else LEVEL_DIFFICULTY[self.level]


def load_bank(path: Path = BANK_PATH) -> list[Item]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [Item(**r) for r in raw]


def p_correct(theta, item: Item):
    return item.c + (1 - item.c) / (1 + np.exp(-item.a * (theta - item.difficulty)))


def fisher_information(theta: float, item: Item) -> float:
    p = float(p_correct(theta, item))
    q = 1 - p
    c = item.c
    if p <= c or p <= 0 or q <= 0:
        return 0.0
    return item.a ** 2 * ((p - c) ** 2 / (1 - c) ** 2) * (q / p)


def prior(mean: float = 0.0) -> np.ndarray:
    pr = np.exp(-0.5 * ((GRID - mean) / PRIOR_SD) ** 2)
    return pr / pr.sum()


def posterior(responses: list[tuple[Item, bool]], prior_mean: float = 0.0) -> np.ndarray:
    post = prior(prior_mean)
    for item, correct in responses:
        p = p_correct(GRID, item)
        post = post * (p if correct else (1 - p))
        post = post / post.sum()
    return post


def estimate(responses: list[tuple[Item, bool]], prior_mean: float = 0.0) -> tuple[float, float]:
    post = posterior(responses, prior_mean)
    mean = float((GRID * post).sum())
    sd = float(np.sqrt(((GRID - mean) ** 2 * post).sum()))
    return mean, sd


def prior_mean_for_level(completed_level: int) -> float:
    """Start the estimate near the learner's last completed book,
    shifted down a little because of the gap."""
    return LEVEL_DIFFICULTY.get(completed_level, 0.0) - 0.5


def should_stop(n_answered: int, se: float) -> bool:
    if n_answered >= MAX_ITEMS:
        return True
    return n_answered >= MIN_ITEMS and se <= TARGET_SE


def next_item(bank: list[Item], asked_ids: set[str], theta: float,
              rng: random.Random | None = None) -> Item | None:
    candidates = [it for it in bank if it.id not in asked_ids]
    if not candidates:
        return None
    rng = rng or random.Random()
    scored = sorted(candidates, key=lambda it: fisher_information(theta, it), reverse=True)
    # Pick randomly among the top 3 so repeated tests don't show identical items.
    return rng.choice(scored[:3])


def make_options(item: Item, bank: list[Item], rng: random.Random | None = None,
                 n: int = 4) -> list[str]:
    rng = rng or random.Random()
    pool = [it.meaning for it in bank
            if it.kind == item.kind and it.meaning != item.meaning]
    same_level = [it.meaning for it in bank if it.kind == item.kind
                  and abs(it.level - item.level) <= 1 and it.meaning != item.meaning]
    distractors = rng.sample(same_level, min(n - 1, len(same_level)))
    while len(distractors) < n - 1 and pool:
        m = rng.choice(pool)
        if m not in distractors:
            distractors.append(m)
    options = distractors + [item.meaning]
    rng.shuffle(options)
    return options


def summarize(bank: list[Item], responses: list[tuple[Item, bool]], theta: float,
              se: float) -> dict:
    """Per-level estimate of how much the learner still knows."""
    by_level: dict[int, dict] = {}
    for lvl in sorted(LEVEL_DIFFICULTY):
        items = [it for it in bank if it.level == lvl]
        if not items:
            continue
        expected = float(np.mean([p_correct(theta, it) for it in items]))
        # Remove the guessing floor so "50%" means "really knows half".
        retained = max(0.0, (expected - GUESS) / (1 - GUESS))
        by_level[lvl] = {"name": LEVEL_NAMES[lvl], "estimated_retained": round(retained, 2)}
    answered = {it.id: ok for it, ok in responses}
    likely_known = [it.id for it in bank
                    if answered.get(it.id, float(p_correct(theta, it)) >= KNOWN_THRESHOLD) is True]
    return {"theta": round(theta, 2), "se": round(se, 2), "by_level": by_level,
            "n_answered": len(responses), "likely_known_item_ids": likely_known}
