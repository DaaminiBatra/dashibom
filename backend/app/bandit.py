"""Learning WHEN to nudge: a Thompson-sampling bandit over hour slots.

Each hour of the day (8am-10pm, learner's time zone) is an "arm". A nudge
sent in that hour is a success if the learner opens it within an hour.
Each arm keeps a Beta(successes + 1, failures + 1) belief; we sample from
every arm and nudge in the hour with the highest sample. Busy hours (meetings)
fade out, and hours the learner actually responds in (metro rides) win.

Evaluation: response rate of bandit-chosen nudges vs the first week's
fixed-schedule nudges.
"""
from __future__ import annotations

import random
from collections import defaultdict

SLOTS = list(range(8, 23))  # 8:00 .. 22:00


def arm_stats(history: list[dict]) -> dict[int, tuple[int, int]]:
    """history rows: {"slot": int, "responded": bool}"""
    stats: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for h in history:
        if h.get("slot") in SLOTS:
            stats[h["slot"]][0 if h.get("responded") else 1] += 1
    return {s: (stats[s][0], stats[s][1]) for s in SLOTS}


def choose_slot(history: list[dict], allowed: list[int] | None = None,
                rng: random.Random | None = None) -> int:
    rng = rng or random.Random()
    stats = arm_stats(history)
    slots = [s for s in (allowed or SLOTS) if s in stats]
    samples = {s: rng.betavariate(stats[s][0] + 1, stats[s][1] + 1) for s in slots}
    return max(samples, key=samples.get)


def response_rates(history: list[dict]) -> dict[int, float | None]:
    return {s: (succ / (succ + fail) if succ + fail else None)
            for s, (succ, fail) in arm_stats(history).items()}
