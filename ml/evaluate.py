"""Offline evaluation on exported review data.

Usage:
    python ml/evaluate.py dashibom-reviews.csv [more.csv ...]

(Download the CSV from the app: Settings -> Download my reviews.)
Prints the memory-model comparison (FSRS vs Dashibom), retention by source,
and the fitted savings multiplier for once-known cards.
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from app import memory_model  # noqa: E402


def load(paths):
    rows = []
    for p in paths:
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                rows.append({
                    **r,
                    "recalled": r["recalled"].lower() == "true",
                    "prior_known": r["prior_known"].lower() == "true",
                    "reps_before": int(r["reps_before"]),
                    "lapses_before": int(r["lapses_before"]),
                    "elapsed_days": float(r["elapsed_days"]),
                    "r_fsrs": float(r["r_fsrs"]),
                    "grade": int(r["grade"]),
                })
    return rows


def savings_rows(rows):
    by_card = defaultdict(list)
    for r in sorted(rows, key=lambda r: r["reviewed_at"]):
        by_card[r["card_id"]].append(r)
    out = []
    for revs in by_card.values():
        if len(revs) >= 2 and revs[0]["prior_known"]:
            out.append({"first_grade": revs[0]["grade"],
                        "days_until_second": revs[1]["elapsed_days"],
                        "recalled_second": revs[1]["recalled"]})
    return out


def main(paths):
    rows = load(paths)
    later = [r for r in rows if r["reps_before"] > 0 and r["elapsed_days"] >= 1]
    by_src = defaultdict(list)
    for r in later:
        by_src[r["source"]].append(r["recalled"])
    print("Retention (reviews >= 1 day apart):")
    for s, v in by_src.items():
        print(f"  {s:9s} n={len(v):4d}  recall={sum(v) / len(v):.3f}")
    print("\nMemory model:")
    print(json.dumps(memory_model.evaluate(rows), indent=2))
    print("\nSavings multiplier:")
    print(json.dumps(memory_model.fit_savings_multiplier(savings_rows(rows)), indent=2))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
