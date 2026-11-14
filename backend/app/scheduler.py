"""Spaced-repetition scheduler.

Baseline: FSRS-4.5 (Free Spaced Repetition Scheduler), implemented from its
published formulas with the default weights.

Dashibom extension ("rusty-aware" scheduling): a card the learner *once knew*
before their gap (prior_known=True) starts with a larger initial stability,
reflecting the "savings" effect from memory research (relearning is faster
than first learning). The size of that boost, `savings_multiplier`, is a
parameter fitted from review data (see memory_model.fit_savings_multiplier).

Important for the experiment: scheduling NEVER depends on a card's source
(life / textbook / webtoon). If life-cards were scheduled differently, any
retention difference between sources would be confounded by scheduling.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone

DECAY = -0.5
FACTOR = 19 / 81  # chosen so retrievability = 0.9 when elapsed == stability

# FSRS-4.5 default weights
W = [0.4872, 1.4003, 3.7145, 13.8206, 5.1618, 1.2298, 0.8975, 0.031, 1.6474,
     0.1367, 1.0461, 2.1072, 0.0793, 0.3246, 1.587, 0.2272, 2.8755]

AGAIN, HARD, GOOD, EASY = 1, 2, 3, 4
DEFAULT_SAVINGS_MULTIPLIER = 2.5
DESIRED_RETENTION = 0.9


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def retrievability(elapsed_days: float, stability: float) -> float:
    """Probability of recall after `elapsed_days` for a memory of `stability`."""
    if stability <= 0:
        return 0.0
    return (1 + FACTOR * max(elapsed_days, 0.0) / stability) ** DECAY


def init_difficulty(grade: int) -> float:
    return _clamp(W[4] - (grade - 3) * W[5], 1, 10)


def init_stability(grade: int) -> float:
    return max(W[grade - 1], 0.1)


def next_difficulty(d: float, grade: int) -> float:
    d2 = d - W[6] * (grade - 3)
    return _clamp(W[7] * init_difficulty(GOOD) + (1 - W[7]) * d2, 1, 10)


def stability_after_recall(d: float, s: float, r: float, grade: int) -> float:
    hard_penalty = W[15] if grade == HARD else 1.0
    easy_bonus = W[16] if grade == EASY else 1.0
    return s * (1 + math.exp(W[8]) * (11 - d) * s ** (-W[9])
                * (math.exp(W[10] * (1 - r)) - 1) * hard_penalty * easy_bonus)


def stability_after_forget(d: float, s: float, r: float) -> float:
    new_s = W[11] * d ** (-W[12]) * ((s + 1) ** W[13] - 1) * math.exp(W[14] * (1 - r))
    return min(new_s, s)  # forgetting never increases stability


def interval_days(stability: float, desired_retention: float = DESIRED_RETENTION) -> int:
    days = stability / FACTOR * (desired_retention ** (1 / DECAY) - 1)
    return max(1, round(days))


@dataclass
class CardState:
    stability: float = 0.0
    difficulty: float = 0.0
    reps: int = 0
    lapses: int = 0
    last_review_at: datetime | None = None
    due_at: datetime | None = None
    prior_known: bool = False

    def to_row(self) -> dict:
        row = asdict(self)
        for k in ("last_review_at", "due_at"):
            row[k] = row[k].isoformat() if row[k] else None
        return row


@dataclass
class ReviewOutcome:
    state: CardState
    retrievability_before: float  # FSRS prediction made BEFORE seeing the answer
    elapsed_days: float


def review(card: CardState, grade: int, now: datetime | None = None,
           savings_multiplier: float = DEFAULT_SAVINGS_MULTIPLIER) -> ReviewOutcome:
    """Apply one review with grade 1-4 and return the new state."""
    if grade not in (AGAIN, HARD, GOOD, EASY):
        raise ValueError("grade must be 1, 2, 3 or 4")
    now = now or datetime.now(timezone.utc)
    new = CardState(**asdict(card))

    if card.reps == 0 or card.stability <= 0:
        elapsed = 0.0
        r_before = 1.0
        s0 = init_stability(grade)
        if card.prior_known:
            # Savings effect: once-known material comes back faster.
            # A failed first review still benefits, but less (sqrt).
            boost = savings_multiplier if grade >= HARD else math.sqrt(savings_multiplier)
            s0 *= boost
        new.stability = s0
        new.difficulty = init_difficulty(grade)
    else:
        last = card.last_review_at or now
        elapsed = max((now - last).total_seconds() / 86400, 0.0)
        r_before = retrievability(elapsed, card.stability)
        new.difficulty = next_difficulty(card.difficulty, grade)
        if grade == AGAIN:
            new.stability = stability_after_forget(card.difficulty, card.stability, r_before)
            new.lapses += 1
        else:
            new.stability = stability_after_recall(card.difficulty, card.stability, r_before, grade)

    new.reps += 1
    new.last_review_at = now
    if grade == AGAIN:
        new.due_at = now + timedelta(minutes=10)
    else:
        new.due_at = now + timedelta(days=interval_days(new.stability))
    return ReviewOutcome(state=new, retrievability_before=r_before, elapsed_days=elapsed)


def predicted_recall_now(card: CardState, now: datetime | None = None) -> float:
    if card.reps == 0 or not card.last_review_at:
        return 0.0
    now = now or datetime.now(timezone.utc)
    elapsed = (now - card.last_review_at).total_seconds() / 86400
    return retrievability(elapsed, card.stability)
