"""Teachable-moment ranker.

Each captured moment becomes a candidate lesson. The ranker scores how worth
learning it is. It starts with a hand-set heuristic, then switches to a
logistic regression trained on the learner's own approve / reject decisions
once enough labels exist. Comparing the two (precision of the top picks) is
one of the project's evaluations.
"""
from __future__ import annotations

import math

import numpy as np

FEATURES = ["n_new_words", "is_ideal_new_words", "length", "polite_or_formal",
            "relationship_work", "checks_passed"]
MIN_LABELS_TO_TRAIN = 20


def features(lesson: dict, relationship: str) -> list[float]:
    n_new = len(lesson.get("new_words") or [])
    length = len(str(lesson.get("korean", "")))
    return [
        float(n_new),
        1.0 if n_new in (1, 2) else 0.0,   # one or two new words is the sweet spot
        math.log1p(length),
        1.0 if lesson.get("target_politeness") in ("polite", "formal") else 0.0,
        1.0 if relationship in ("manager", "colleague") else 0.0,
        1.0 if lesson.get("checks_passed") else 0.0,
    ]


def heuristic_score(f: list[float]) -> float:
    n_new, ideal, log_len, polite, work, ok = f
    score = 0.5 + 0.25 * ideal - 0.1 * max(0.0, n_new - 2)
    score -= 0.1 * abs(log_len - math.log1p(20))  # prefer short-to-medium sentences
    score += 0.05 * polite + 0.05 * work + 0.15 * ok
    return float(min(max(score, 0.0), 1.0))


class LearnedRanker:
    def __init__(self, w: np.ndarray, b: float, mean: np.ndarray, std: np.ndarray):
        self.w, self.b, self.mean, self.std = w, b, mean, std

    def score(self, f: list[float]) -> float:
        x = (np.array(f) - self.mean) / self.std
        return float(1 / (1 + np.exp(-(x @ self.w + self.b))))


def train(rows: list[tuple[list[float], bool]], l2: float = 0.5,
          lr: float = 0.2, epochs: int = 500) -> LearnedRanker | None:
    labels = {y for _, y in rows}
    if len(rows) < MIN_LABELS_TO_TRAIN or len(labels) < 2:
        return None
    X = np.array([f for f, _ in rows])
    y = np.array([1.0 if ok else 0.0 for _, ok in rows])
    mean, std = X.mean(axis=0), X.std(axis=0)
    std[std == 0] = 1.0
    Xs = (X - mean) / std
    w, b = np.zeros(X.shape[1]), 0.0
    for _ in range(epochs):
        p = 1 / (1 + np.exp(-(Xs @ w + b)))
        w -= lr * (Xs.T @ (p - y) / len(y) + l2 * w / len(y))
        b -= lr * float(np.mean(p - y))
    return LearnedRanker(w, b, mean, std)


def score(f: list[float], model: LearnedRanker | None) -> tuple[float, str]:
    if model is None:
        return heuristic_score(f), "heuristic"
    return model.score(f), "learned"
