"""Who is calling? Two ways in:

1. The web app sends the user's Supabase login token (Authorization: Bearer).
   We ask Supabase Auth to confirm it and return the user id.
2. The Apple Watch shortcut sends a personal capture token (X-Capture-Token).
   Only its SHA-256 hash is stored, so a database leak doesn't expose it.
"""
from __future__ import annotations

import hashlib
import secrets

import httpx
from fastapi import Header, HTTPException

from .config import settings
from .db import DB, eq


def verify_user_token(token: str) -> str:
    r = httpx.get(f"{settings.supabase_url}/auth/v1/user",
                  headers={"apikey": settings.supabase_publishable_key,
                           "Authorization": f"Bearer {token}"}, timeout=10.0)
    if r.status_code != 200:
        raise HTTPException(401, "Please sign in again.")
    return r.json()["id"]


def current_user(authorization: str = Header(default="")) -> str:
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Missing sign-in token.")
    return verify_user_token(authorization.split(" ", 1)[1])


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_capture_token() -> str:
    return "dsb_" + secrets.token_urlsafe(24)


def user_from_capture_token(db: DB, token: str) -> str:
    if not token:
        raise HTTPException(401, "Missing capture token.")
    row = db.one("profiles", {"capture_token_hash": eq(hash_token(token)), "select": "id"})
    if not row:
        raise HTTPException(401, "Unknown capture token. Create a new one in Settings.")
    return row["id"]
