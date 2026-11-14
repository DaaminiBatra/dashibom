"""Dashibom memory model: predicts whether a review will be recalled.

The baseline is FSRS's own retrievability R. The Dashibom model is a
regularised logistic regression on top of FSRS that adds what FSRS ignores:

  * prior_known   - was this item learned before the gap? (rusty vs new)
  * source        - life moment / textbook / webtoon (self-reference effect)
  * reps, lapses  - review history
  * log elapsed   - time since last review

Evaluation compares the two on held-out reviews with log loss and AUC.
If the learned coefficient on `source_life` is positive and the model beats
FSRS, that is evidence for the self-reference effect in this pilot.

Pure numpy, so it trains in milliseconds on a free CPU.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import scheduler

FEATURES = ["logit_r_fsrs", "prior_known", "source_life", "source_webtoon",
            "log_reps", "lapses", "log_elapsed"]
MIN_REVIEWS_TO_TRAIN = 50


def _logit(p: float, eps: float = 1e-4) -> float:
    p = min(max(p, eps), 1 - eps)
    return math.log(p / (1 - p))


def _sigmoid(z):
    return 1 / (1 + np.exp(-z))


def featurize(review: dict) -> list[float]:
    """`review` needs: r_fsrs, prior_known, source, reps_before, lapses_before, elapsed_days."""
    return [
        _logit(float(review["r_fsrs"])),
        1.0 if review.get("prior_known") else 0.0,
        1.0 if review.get("source") == "life" else 0.0,
        1.0 if review.get("source") == "webtoon" else 0.0,
        math.log1p(float(review.get("reps_before", 0))),
        float(review.get("lapses_before", 0)),
        math.log1p(float(review.get("elapsed_days", 0))),
    ]


@dataclass
class RecallModel:
    weights: np.ndarray
    bias: float
    mean: np.ndarray
    std: np.ndarray

    def predict(self, rows: list[dict]) -> np.ndarray:
        X = (np.array([featurize(r) for r in rows]) - self.mean) / self.std
        return _sigmoid(X @ self.weights + self.bias)

    def coefficients(self) -> dict[str, float]:
        # Coefficients on standardised features: comparable in size.
        return {f: round(float(w), 4) for f, w in zip(FEATURES, self.weights)}


def train(rows: list[dict], l2: float = 0.1, lr: float = 0.1, epochs: int = 800) -> RecallModel:
    if len(rows) < 2:
        raise ValueError("need at least 2 reviews")
    X = np.array([featurize(r) for r in rows])
    y = np.array([1.0 if r["recalled"] else 0.0 for r in rows])
    mean, std = X.mean(axis=0), X.std(axis=0)
    std[std == 0] = 1.0
    Xs = (X - mean) / std
    w = np.zeros(X.shape[1])
    b = _logit(float(np.clip(y.mean(), 0.01, 0.99)))
    n = len(y)
    for _ in range(epochs):
        p = _sigmoid(Xs @ w + b)
        grad_w = Xs.T @ (p - y) / n + l2 * w / n
        grad_b = float(np.mean(p - y))
        w -= lr * grad_w
        b -= lr * grad_b
    return RecallModel(weights=w, bias=b, mean=mean, std=std)


def log_loss(y: np.ndarray, p: np.ndarray, eps: float = 1e-6) -> float:
    p = np.clip(p, eps, 1 - eps)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def auc(y: np.ndarray, p: np.ndarray) -> float | None:
    """Area under the ROC curve via the rank-sum formula (ties averaged)."""
    pos, neg = int(y.sum()), int(len(y) - y.sum())
    if pos == 0 or neg == 0:
        return None
    order = np.argsort(p)
    ranks = np.empty(len(p))
    sorted_p = p[order]
    i = 0
    while i < len(p):
        j = i
        while j + 1 < len(p) and sorted_p[j + 1] == sorted_p[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return float((ranks[y == 1].sum() - pos * (pos + 1) / 2) / (pos * neg))


def evaluate(rows: list[dict], test_fraction: float = 0.3) -> dict:
    """Time-ordered split: train on earlier reviews, test on later ones."""
    if len(rows) < MIN_REVIEWS_TO_TRAIN:
        return {"status": "not_enough_data", "n_reviews": len(rows),
                "needed": MIN_REVIEWS_TO_TRAIN}
    rows = sorted(rows, key=lambda r: r["reviewed_at"])
    cut = int(len(rows) * (1 - test_fraction))
    train_rows, test_rows = rows[:cut], rows[cut:]
    model = train(train_rows)
    y = np.array([1.0 if r["recalled"] else 0.0 for r in test_rows])
    p_fsrs = np.array([float(r["r_fsrs"]) for r in test_rows])
    p_model = model.predict(test_rows)
    return {
        "status": "ok",
        "n_train": len(train_rows),
        "n_test": len(test_rows),
        "fsrs": {"log_loss": log_loss(y, p_fsrs), "auc": auc(y, p_fsrs)},
        "dashibom": {"log_loss": log_loss(y, p_model), "auc": auc(y, p_model)},
        "coefficients": model.coefficients(),
    }


def fit_savings_multiplier(first_reviews: list[dict],
                           grid: tuple[float, ...] = (1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0)) -> dict:
    """Choose the savings multiplier that best predicts the SECOND review of
    once-known cards.

    Each row: first_grade (1-4), days_until_second (float), recalled_second (bool).
    For each candidate multiplier we recompute the stability after the first
    review, predict recall at the second review, and keep the multiplier with
    the lowest log loss. A best value of 1.0 would mean "no savings effect".
    """
    if not first_reviews:
        return {"status": "not_enough_data"}
    y = np.array([1.0 if r["recalled_second"] else 0.0 for r in first_reviews])
    results = {}
    for m in grid:
        preds = []
        for r in first_reviews:
            g = int(r["first_grade"])
            s0 = scheduler.init_stability(g) * (m if g >= 2 else math.sqrt(m))
            preds.append(scheduler.retrievability(float(r["days_until_second"]), s0))
        results[m] = log_loss(y, np.array(preds))
    best = min(results, key=results.get)
    return {"status": "ok", "best_multiplier": best,
            "log_loss_by_multiplier": {str(k): round(v, 4) for k, v in results.items()},
            "n": len(first_reviews)}
