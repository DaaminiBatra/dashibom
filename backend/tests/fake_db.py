"""In-memory stand-in for the Supabase REST client, for tests."""
from __future__ import annotations

import copy
import uuid
from datetime import datetime, timezone


def _match(row: dict, key: str, cond: str) -> bool:
    op, _, val = cond.partition(".")
    v = row.get(key)
    if op == "eq":
        return str(v).lower() == val.lower() if isinstance(v, bool) else str(v) == val
    if op == "lte":
        return v is not None and str(v) <= val
    if op == "in":
        return str(v) in val.strip("()").split(",")
    if op == "like":
        import fnmatch
        return v is not None and fnmatch.fnmatchcase(str(v), val)
    if op == "is":
        return v is None if val == "null" else True
    raise NotImplementedError(op)


class FakeDB:
    def __init__(self):
        self.tables: dict[str, list[dict]] = {}
        self._seq = 0

    def _defaults(self, table: str, row: dict) -> dict:
        row = copy.deepcopy(row)
        now = datetime.now(timezone.utc).isoformat()
        self._seq += 1
        row.setdefault("id", str(uuid.uuid4()) if table not in ("reviews", "rust_responses") else self._seq)
        defaults = {
            "profiles": {"completed_level": 4, "savings_multiplier": 2.5, "theta": None,
                         "capture_token_hash": None, "created_at": now},
            "rust_sessions": {"status": "active", "created_at": now},
            "rust_responses": {"answered_at": now},
            "moments": {"status": "pending", "created_at": now, "capture_channel": "phone",
                        "lesson": None, "features": None, "rank_score": None},
            "cards": {"stability": 0.0, "difficulty": 0.0, "reps": 0, "lapses": 0,
                      "last_review_at": None, "due_at": now, "prior_known": False,
                      "item_id": None, "extra": None},
            "reviews": {"reviewed_at": now},
            "nudges": {"sent_at": now, "opened_at": None},
        }.get(table, {})
        return {**defaults, **row}

    def select(self, table, params):
        rows = self.tables.get(table, [])
        for k, cond in params.items():
            if k in ("select", "order", "limit", "on_conflict"):
                continue
            rows = [r for r in rows if _match(r, k, cond)]
        if "order" in params:
            key = params["order"].split(",")[0].split(".")[0]
            desc = ".desc" in params["order"].split(",")[0]
            rows = sorted(rows, key=lambda r: (r.get(key) is None, r.get(key) or 0), reverse=desc)
        if "limit" in params:
            rows = rows[: int(params["limit"])]
        return copy.deepcopy(rows)

    def one(self, table, params):
        rows = self.select(table, {**params, "limit": "1"})
        return rows[0] if rows else None

    def insert(self, table, rows, upsert_on=None, ignore_duplicates=False):
        rows = rows if isinstance(rows, list) else [rows]
        out = []
        t = self.tables.setdefault(table, [])
        for r in rows:
            if upsert_on:
                keys = upsert_on.split(",")
                existing = next((x for x in t if all(x.get(k) == r.get(k) for k in keys)), None)
                if existing:
                    if not ignore_duplicates:
                        existing.update(copy.deepcopy(r))
                        out.append(copy.deepcopy(existing))
                    continue
            full = self._defaults(table, r)
            t.append(full)
            out.append(copy.deepcopy(full))
        return out

    def update(self, table, params, values):
        out = []
        for r in self.tables.get(table, []):
            if all(_match(r, k, c) for k, c in params.items()):
                r.update(copy.deepcopy(values))
                out.append(copy.deepcopy(r))
        return out

    def delete(self, table, params):
        self.tables[table] = [r for r in self.tables.get(table, [])
                              if not all(_match(r, k, c) for k, c in params.items())]
