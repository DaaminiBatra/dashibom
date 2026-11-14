"""Minimal Supabase (PostgREST) client used by the backend with the secret key.

The secret key bypasses Row Level Security, so EVERY query in this codebase
filters by the logged-in user's id.
"""
from __future__ import annotations

from typing import Any

import httpx

from .config import settings


class DBError(RuntimeError):
    pass


def _headers(prefer: str | None = None) -> dict[str, str]:
    key = settings.supabase_secret_key
    h = {"apikey": key, "Content-Type": "application/json"}
    if not key.startswith("sb_"):
        # legacy JWT-style service_role key
        h["Authorization"] = f"Bearer {key}"
    if prefer:
        h["Prefer"] = prefer
    return h


class DB:
    def __init__(self, base_url: str | None = None, client: httpx.Client | None = None):
        self.base = (base_url or settings.supabase_url) + "/rest/v1"
        self.http = client or httpx.Client(timeout=20.0)

    def _check(self, r: httpx.Response) -> Any:
        if r.status_code >= 400:
            raise DBError(f"{r.status_code}: {r.text[:300]}")
        return r.json() if r.content else None

    def select(self, table: str, params: dict[str, str]) -> list[dict]:
        r = self.http.get(f"{self.base}/{table}", params=params, headers=_headers())
        return self._check(r) or []

    def one(self, table: str, params: dict[str, str]) -> dict | None:
        rows = self.select(table, {**params, "limit": "1"})
        return rows[0] if rows else None

    def insert(self, table: str, rows: dict | list[dict], upsert_on: str | None = None,
               ignore_duplicates: bool = False) -> list[dict]:
        prefer = "return=representation"
        params = {}
        if upsert_on:
            prefer += ",resolution=" + ("ignore-duplicates" if ignore_duplicates else "merge-duplicates")
            params["on_conflict"] = upsert_on
        r = self.http.post(f"{self.base}/{table}", json=rows, params=params,
                           headers=_headers(prefer))
        return self._check(r) or []

    def update(self, table: str, params: dict[str, str], values: dict) -> list[dict]:
        r = self.http.patch(f"{self.base}/{table}", params=params, json=values,
                            headers=_headers("return=representation"))
        return self._check(r) or []

    def delete(self, table: str, params: dict[str, str]) -> None:
        r = self.http.delete(f"{self.base}/{table}", params=params, headers=_headers())
        self._check(r)


def eq(v: Any) -> str:
    return f"eq.{v}"
