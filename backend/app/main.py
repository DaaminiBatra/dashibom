"""Dashibom (다시 봄) API."""
from __future__ import annotations

import csv
import io
import random
import json
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from fastapi import Form, BackgroundTasks, Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from . import asr, bandit, irt, korean_speech, memory_model, push, ranker, scheduler, webtoon
from . import korean_nlp as nlp
from .auth import current_user, hash_token, new_capture_token, user_from_capture_token
from .config import settings
from .db import DB, eq
from .lesson import Tools, build_lesson
from . import krdict, listen, voiceprint
from .speech_check import check_korean
from .db import DBError
from .llm import RECENT_CALLS, GeminiClient, LLMError, candidate_models

app = FastAPI(title="Dashibom API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins,
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

RELATIONSHIPS = list(nlp.POLITENESS_BY_RELATIONSHIP)
MAX_NUDGES_PER_DAY = 3
FIXED_SLOTS = (9, 13, 19)


@lru_cache(maxsize=1)
def _db() -> DB:
    return DB()


def get_db() -> DB:
    return _db()


def get_llm() -> GeminiClient:
    return GeminiClient()


@lru_cache(maxsize=1)
def get_bank() -> list[irt.Item]:
    return irt.load_bank()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_ts(v: str | None) -> datetime | None:
    return datetime.fromisoformat(v.replace("Z", "+00:00")) if v else None


# ---------------------------------------------------------------- profile
def _level(profile: dict) -> int:
    lvl = profile.get("completed_level")
    return 4 if lvl is None else int(lvl)


def ensure_profile(db: DB, user_id: str) -> dict:
    row = db.one("profiles", {"id": eq(user_id)})
    if row:
        return row
    db.insert("profiles", {"id": user_id}, upsert_on="id", ignore_duplicates=True)
    return db.one("profiles", {"id": eq(user_id)}) or {"id": user_id, "completed_level": 4}


class SetupIn(BaseModel):
    display_name: str | None = None
    completed_level: int = Field(4, ge=0, le=4)
    gap_months: int | None = Field(None, ge=0, le=240)
    consent: bool


@app.get("/health")
def health():
    return {"ok": True, "service": "dashibom"}


_ai_check: dict = {}


@app.get("/health/ai")
def health_ai():
    """Checks that the tutor model answers, and shows recent call timings."""
    ttl = 600 if _ai_check.get("result", {}).get("ok") else 30
    if _ai_check and time.time() - _ai_check["at"] < ttl:
        return {**_ai_check["result"], "recent_calls": list(RECENT_CALLS)[-12:]}
    try:
        out = get_llm().json('Return {"ok": true} as JSON.', temperature=0)
        result = {"ok": bool(out.get("ok")), "model_candidates": candidate_models(),
                  "speech_to_text": "groq-whisper" if settings.groq_api_key else "gemini",
                  "dictionary": "krdict" if krdict.available() else "off"}
    except Exception as e:  # never let the health check itself crash
        result = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}"}
    _ai_check.update(at=time.time(), result=result)
    return {**result, "recent_calls": list(RECENT_CALLS)[-12:]}


@app.get("/me")
def me(user_id: str = Depends(current_user), db: DB = Depends(get_db)):
    p = ensure_profile(db, user_id)
    p.pop("capture_token_hash", None)
    return p


@app.post("/me/setup")
def setup(body: SetupIn, user_id: str = Depends(current_user), db: DB = Depends(get_db)):
    if not body.consent:
        raise HTTPException(400, "Consent is needed to use Dashibom.")
    ensure_profile(db, user_id)
    db.update("profiles", {"id": eq(user_id)}, {
        "display_name": body.display_name, "completed_level": body.completed_level,
        "gap_months": body.gap_months, "consent_at": now_utc().isoformat()})
    return {"ok": True}


@app.post("/me/capture-token")
def make_capture_token(user_id: str = Depends(current_user), db: DB = Depends(get_db)):
    """Create (or replace) the personal token used by the Apple Watch shortcut."""
    token = new_capture_token()
    ensure_profile(db, user_id)
    db.update("profiles", {"id": eq(user_id)}, {"capture_token_hash": hash_token(token)})
    return {"token": token, "note": "Shown once. Paste it into the Dashibom shortcut."}


@app.delete("/me/data")
def delete_my_data(user_id: str = Depends(current_user), db: DB = Depends(get_db)):
    """Delete everything this learner has stored (moments, cards, reviews...)."""
    for table in ("speech_attempts", "reviews", "nudges", "cards", "moments", "rust_responses",
                  "rust_sessions", "push_subscriptions"):
        db.delete(table, {"user_id": eq(user_id)})
    db.update("profiles", {"id": eq(user_id)}, {"theta": None, "capture_token_hash": None})
    return {"ok": True}


# ---------------------------------------------------------------- rust check
class AnswerIn(BaseModel):
    item_id: str
    choice: str | None = None  # None = "I don't know"


def _item_payload(item: irt.Item, options: list[str]) -> dict:
    return {"id": item.id, "kind": item.kind, "korean": item.korean,
            "level": item.level, "options": options}


def _responses(db: DB, session_id: str, bank_by_id: dict) -> list[tuple[irt.Item, bool]]:
    rows = db.select("rust_responses", {"session_id": eq(session_id), "order": "answered_at"})
    return [(bank_by_id[r["item_id"]], r["correct"]) for r in rows if r["item_id"] in bank_by_id]


@app.post("/rustcheck/start")
def rust_start(user_id: str = Depends(current_user), db: DB = Depends(get_db)):
    profile = ensure_profile(db, user_id)
    bank = get_bank()
    theta0 = irt.prior_mean_for_level(_level(profile))
    item = irt.next_item(bank, set(), theta0)
    options = irt.make_options(item, bank)
    s = db.insert("rust_sessions", {"user_id": user_id, "current_item_id": item.id,
                                    "current_options": options})[0]
    return {"session_id": s["id"], "item": _item_payload(item, options),
            "n_answered": 0, "max_items": irt.MAX_ITEMS}


@app.post("/rustcheck/{session_id}/answer")
def rust_answer(session_id: str, body: AnswerIn, user_id: str = Depends(current_user),
                db: DB = Depends(get_db)):
    s = db.one("rust_sessions", {"id": eq(session_id), "user_id": eq(user_id)})
    if not s or s["status"] != "active":
        raise HTTPException(404, "This rust check is not active.")
    if s["current_item_id"] != body.item_id:
        raise HTTPException(409, "That question was already answered.")
    bank = get_bank()
    by_id = {it.id: it for it in bank}
    item = by_id[body.item_id]
    correct = body.choice is not None and body.choice == item.meaning
    db.insert("rust_responses", {"session_id": session_id, "user_id": user_id,
                                 "item_id": item.id, "correct": correct})

    profile = ensure_profile(db, user_id)
    level = _level(profile)
    responses = _responses(db, session_id, by_id)
    theta, se = irt.estimate(responses, irt.prior_mean_for_level(level))
    feedback = {"correct": correct, "answer": item.meaning}

    if irt.should_stop(len(responses), se):
        result = irt.summarize(bank, responses, theta, se)
        db.update("rust_sessions", {"id": eq(session_id)}, {
            "status": "finished", "result": result, "finished_at": now_utc().isoformat(),
            "current_item_id": None})
        db.update("profiles", {"id": eq(user_id)}, {"theta": theta})
        n_cards = seed_textbook_cards(db, user_id, bank, responses, result, level)
        return {"done": True, "feedback": feedback, "result": result, "cards_created": n_cards}

    nxt = irt.next_item(bank, {it.id for it, _ in responses}, theta)
    options = irt.make_options(nxt, bank)
    db.update("rust_sessions", {"id": eq(session_id)},
              {"current_item_id": nxt.id, "current_options": options})
    return {"done": False, "feedback": feedback, "item": _item_payload(nxt, options),
            "n_answered": len(responses), "max_items": irt.MAX_ITEMS,
            "theta": round(theta, 2), "se": round(se, 2)}


TEXTBOOK_PREFIX = "sj"      # item ids from the Sejong Korean 1-4 workbooks (old edition)
SPREAD_DAYS = 60            # rusty cards are re-introduced gradually, ~15-20 a day


def lesson_label(it: irt.Item) -> str:
    if not it.lesson:
        return irt.LEVEL_NAMES[it.level]
    return f"{irt.LEVEL_NAMES[it.level]} · Lesson {it.lesson}" + (f" · {it.title}" if it.title else "")


def seed_textbook_cards(db: DB, user_id: str, bank: list[irt.Item],
                        responses: list[tuple[irt.Item, bool]], result: dict,
                        completed_level: int, all_books: bool = False) -> int:
    """Turn the workbook vocabulary and grammar into flashcards.
    Books already completed -> prior_known (rusty) cards, in book/lesson order:
      missed in the rust check      -> due now (relearn first)
      not tested / probably rusty   -> spread over the first half of SPREAD_DAYS
      probably still known          -> spread over the second half
    The next book up -> new cards, introduced after that."""
    now = now_utc()
    answered = {it.id: ok for it, ok in responses}
    known = set(result.get("likely_known_item_ids") or [])
    prior_items = [it for it in bank if it.level <= completed_level]
    rusty = [it for it in prior_items if answered.get(it.id) is not False and it.id not in known]
    fine = [it for it in prior_items if it.id in known and answered.get(it.id) is not False]
    half = SPREAD_DAYS / 2
    due_at = {}
    for it in prior_items:
        if answered.get(it.id) is False:
            due_at[it.id] = now
    for group, start in ((rusty, 0.0), (fine, half)):
        for i, it in enumerate(group):
            due_at[it.id] = now + timedelta(days=start + half * i / max(len(group), 1), hours=1)
    nxt = [it for it in bank if it.level > completed_level and (all_books or it.level == completed_level + 1)]
    for i, it in enumerate(nxt):
        due_at[it.id] = now + timedelta(days=SPREAD_DAYS + 30 * i / max(len(nxt), 1))
    rows = []
    for it in bank:
        if it.id not in due_at:
            continue
        rows.append({"user_id": user_id, "source": "textbook", "item_id": it.id,
                     "front": it.korean, "back": it.meaning, "prior_known": it.level <= completed_level,
                     "extra": {"kind": it.kind, "level": it.level, "lesson": it.lesson,
                               "title": it.title, "category": it.category,
                               "level_name": lesson_label(it)},
                     "due_at": due_at[it.id].isoformat()})
    for i in range(0, len(rows), 500):
        db.insert("cards", rows[i:i + 500], upsert_on="user_id,item_id", ignore_duplicates=True)
    return len(rows)


def sync_textbook(db: DB, user_id: str) -> None:
    """Make sure the learner has a card for every workbook item. Accounts created
    before the workbook vocabulary existed get the real Sejong cards (their old
    placeholder cards are retired); an interrupted earlier seed is completed.
    Existing cards are never touched (insert ignores duplicates)."""
    have = {c["item_id"] for c in db.select("cards", {"user_id": eq(user_id), "select": "item_id",
                                                      "item_id": f"like.{TEXTBOOK_PREFIX}*", "limit": "5000"})}
    bank = get_bank()
    if len(have) >= len(bank):
        return
    profile = ensure_profile(db, user_id)
    seed_textbook_cards(db, user_id, [it for it in bank if it.id not in have], [], {}, _level(profile),
                        all_books=True)


# ---------------------------------------------------------------- moments
class MomentIn(BaseModel):
    text: str = Field(min_length=2, max_length=600)
    relationship: str = "friend"
    channel: str = "phone"


class ShortcutIn(BaseModel):
    text: str = Field(min_length=2, max_length=600)
    relationship: str | None = None


@lru_cache(maxsize=8)
def textbook_lemmas(completed_level: int) -> frozenset[str]:
    """Content words of every workbook vocabulary item up to the learner's book."""
    out = set()
    for it in get_bank():
        if it.kind == "vocab" and it.level <= completed_level:
            for part in it.korean.split("/"):
                out.update(nlp.content_lemmas(part))
    return frozenset(out)


def known_lemmas_for(db: DB, user_id: str, completed_level: int) -> set[str]:
    known = set(textbook_lemmas(completed_level))
    for c in db.select("cards", {"user_id": eq(user_id), "source": "in.(life,webtoon)",
                                 "select": "extra"}):
        known.update((c.get("extra") or {}).get("lemmas") or [])
    return known


def level_description(completed_level: int) -> str:
    if completed_level <= 0:
        return "beginner"
    return (f"finished {irt.LEVEL_NAMES[min(completed_level, 4)]}"
            f" (roughly upper-beginner), returning after a gap")


def _ranker_for(db: DB, user_id: str):
    rows = db.select("moments", {"user_id": eq(user_id), "status": "in.(approved,rejected)",
                                 "select": "features,status"})
    labelled = [(r["features"], r["status"] == "approved") for r in rows if r.get("features")]
    return ranker.train(labelled)


def create_moment(db: DB, user_id: str, text: str, relationship: str, channel: str) -> dict:
    """Save the moment right away; the Korean lesson is made in the background."""
    if relationship not in RELATIONSHIPS:
        relationship = "friend"
    ensure_profile(db, user_id)
    return db.insert("moments", {"user_id": user_id, "text": text.strip(),
                                 "relationship": relationship, "capture_channel": channel})[0]


def fill_moment(db: DB, llm, user_id: str, moment_id: str) -> None:
    m = db.one("moments", {"id": eq(moment_id), "user_id": eq(user_id)})
    if not m:
        return
    level = _level(ensure_profile(db, user_id))
    started = time.perf_counter()
    try:
        lesson = build_lesson(m["text"], m["relationship"], known_lemmas_for(db, user_id, level),
                              level_description(level), llm,
                              Tools(dictionary=krdict.lookup)).to_dict()
        lesson["lemmas"] = nlp.content_lemmas(lesson["korean"])
        f = ranker.features(lesson, m["relationship"])
        score, kind = ranker.score(f, _ranker_for(db, user_id))
        update = {"lesson": lesson, "features": f, "rank_score": score, "ranker": kind,
                  "status": "pending"}
    except LLMError as e:
        update = {"status": "failed", "lesson": {"error": str(e)}}
    except Exception as e:  # never leave a moment stuck in "preparing"
        update = {"status": "failed", "lesson": {"error": f"{type(e).__name__}: {e}"[:300]}}
    print(f"[moment] {moment_id} -> {update['status']} "
          f"in {round((time.perf_counter() - started) * 1000)} ms", flush=True)
    try:
        db.update("moments", {"id": eq(moment_id)}, update)
    except Exception as e:  # e.g. the database refused the lesson: still mark it failed
        print(f"[moment] {moment_id} save failed: {e}", flush=True)
        db.update("moments", {"id": eq(moment_id)},
                  {"status": "failed", "lesson": {"error": "Could not save the lesson."}})


@app.post("/moments")
def add_moment(body: MomentIn, tasks: BackgroundTasks, user_id: str = Depends(current_user),
               db: DB = Depends(get_db), llm=Depends(get_llm)):
    channel = body.channel if body.channel in ("phone", "voice", "listening") else "phone"
    m = create_moment(db, user_id, body.text, body.relationship, channel)
    tasks.add_task(fill_moment, db, llm, user_id, m["id"])
    return m


@app.get("/moments/{moment_id}")
def get_moment(moment_id: str, user_id: str = Depends(current_user), db: DB = Depends(get_db)):
    m = db.one("moments", {"id": eq(moment_id), "user_id": eq(user_id)})
    if not m:
        raise HTTPException(404, "Moment not found.")
    return m


@app.post("/capture/shortcut")
def capture_from_watch(body: ShortcutIn, tasks: BackgroundTasks,
                       x_capture_token: str = Header(default=""),
                       db: DB = Depends(get_db), llm=Depends(get_llm)):
    """Plain-text reply so the Apple Shortcut can show it directly."""
    user_id = user_from_capture_token(db, x_capture_token)
    rel = normalize_relationship(body.relationship)
    m = create_moment(db, user_id, body.text, rel, "watch")
    tasks.add_task(fill_moment, db, llm, user_id, m["id"])
    return PlainTextResponse("Saved! Your Korean will be ready in Dashibom in a few seconds.")


RELATIONSHIP_ALIASES = {
    "manager": "manager", "boss": "manager",
    "colleague": "colleague", "coworker": "colleague",
    "someone new": "stranger", "stranger": "stranger",
    "elder in family": "family_elder", "family elder": "family_elder", "family_elder": "family_elder",
    "parent": "family_elder", "friend": "friend", "sibling": "sibling",
    "myself": "self", "self": "self", "me": "self",
}


def normalize_relationship(value: str | None) -> str:
    """Accept the friendly labels a person picks in the Shortcut ("Elder in family")."""
    key = " ".join(str(value or "").strip().lower().replace("_", " ").split())
    return RELATIONSHIP_ALIASES.get(key) or RELATIONSHIP_ALIASES.get(key.replace(" ", "_"), "friend")


@app.get("/moments")
def list_moments(status: str = "pending", user_id: str = Depends(current_user),
                 db: DB = Depends(get_db)):
    order = "rank_score.desc.nullslast,created_at.desc" if status == "pending" else "created_at.desc"
    return db.select("moments", {"user_id": eq(user_id), "status": eq(status),
                                 "order": order, "limit": "50"})


class DecisionIn(BaseModel):
    approve: bool


@app.post("/moments/{moment_id}/decision")
def decide(moment_id: str, body: DecisionIn, user_id: str = Depends(current_user),
           db: DB = Depends(get_db)):
    m = db.one("moments", {"id": eq(moment_id), "user_id": eq(user_id)})
    if not m or m["status"] not in ("pending", "failed"):
        raise HTTPException(404, "Moment not found or already decided.")
    if m["status"] == "failed" and body.approve:
        raise HTTPException(400, "This moment has no lesson yet. Try again first.")
    if body.approve and not (m.get("lesson") or {}).get("korean"):
        raise HTTPException(409, "The Korean is still being prepared.")
    status = "approved" if body.approve else "rejected"
    db.update("moments", {"id": eq(moment_id)}, {"status": status,
                                                 "decided_at": now_utc().isoformat()})
    card = None
    if body.approve:
        L = m["lesson"]
        card = db.insert("cards", {
            "user_id": user_id, "source": "life", "moment_id": moment_id,
            "front": L["korean"], "back": L["meaning"], "prior_known": False,
            "extra": {"romanization": L.get("romanization"), "parts": L.get("parts"),
                      "mnemonic": L.get("mnemonic"), "note": L.get("note"),
                      "politeness": L.get("politeness"), "lemmas": L.get("lemmas"),
                      "new_words": L.get("new_words"), "context": m["text"],
                      "relationship": m["relationship"],
                      "captured_at": m["created_at"]},
            "due_at": now_utc().isoformat()})[0]
    return {"status": status, "card": card}


@app.post("/moments/{moment_id}/retry")
def retry(moment_id: str, tasks: BackgroundTasks, user_id: str = Depends(current_user),
          db: DB = Depends(get_db), llm=Depends(get_llm)):
    m = db.one("moments", {"id": eq(moment_id), "user_id": eq(user_id)})
    if not m:
        raise HTTPException(404, "Moment not found.")
    m = db.update("moments", {"id": eq(moment_id)}, {"status": "pending", "lesson": None})[0]
    tasks.add_task(fill_moment, db, llm, user_id, moment_id)
    return m


@app.post("/transcribe")
def transcribe(audio: UploadFile = File(...), lang: str | None = None,
               user_id: str = Depends(current_user)):
    # A plain (non-async) endpoint runs in a worker thread, so a slow transcription
    # never freezes the server or its health check.
    data = audio.file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "Recording too long (max ~10 MB).")
    suffix = "." + (audio.filename or "a.webm").rsplit(".", 1)[-1]
    try:
        out = asr.transcribe(data, suffix=suffix, language="ko" if lang == "ko" else None)
        if lang == "ko" and out.get("text") and not korean_speech.normalize(out["text"]):
            raise HTTPException(422, "That didn’t come through as Korean. Try again, speaking a little slower.")
        return out
    except asr.ASRUnavailable as e:
        raise HTTPException(503, str(e))


# ---------------------------------------------------------------- listening mode
MAX_CHUNK_BYTES = 3 * 1024 * 1024   # ~90 s of 16 kHz WAV; the app sends ~20 s


@app.post("/voice/enroll")
def voice_enroll(clips: list[UploadFile] = File(...), user_id: str = Depends(current_user)):
    """Learn the learner's voice from 3-4 read sentences. The voiceprint is
    returned to the phone and kept there; the server stores nothing."""
    if not 2 <= len(clips) <= 6:
        raise HTTPException(400, "Record 2 to 6 sentences.")
    try:
        audio = []
        for c in clips:
            data = c.file.read()
            if len(data) > MAX_CHUNK_BYTES:
                raise HTTPException(413, "A sentence recording is too long.")
            audio.append(voiceprint.read_wav(data))
        return voiceprint.enroll(audio)
    except voiceprint.AudioError as e:
        raise HTTPException(422, str(e))


@app.post("/listen/chunk")
def listen_chunk(audio: UploadFile = File(...), voiceprint_json: str = Form(...),
                 user_id: str = Depends(current_user), llm=Depends(get_llm)):
    """One chunk of listening: keep only the learner's voice, transcribe it,
    suggest lines to learn. Audio and transcript are not stored."""
    data = audio.file.read()
    if len(data) > MAX_CHUNK_BYTES:
        raise HTTPException(413, "Chunk too long.")
    try:
        vp = json.loads(voiceprint_json)
        x = voiceprint.read_wav(data)
        mine = voiceprint.keep_my_speech(x, vp)
    except (ValueError, TypeError) as e:   # AudioError is a ValueError
        raise HTTPException(422, str(e) if isinstance(e, voiceprint.AudioError) else "Bad voice sample.")
    out = {"kept_seconds": mine["kept_seconds"], "dropped_seconds": mine["dropped_seconds"],
           "segments": mine["segments"], "transcript": "", "suggestions": []}
    if mine["kept_seconds"] < 1.0:
        return out
    try:
        text = (asr.transcribe(voiceprint.write_wav(mine["audio"]), suffix=".wav").get("text") or "").strip()
    except asr.ASRUnavailable as e:
        raise HTTPException(503, str(e))
    out["transcript"] = text
    out["suggestions"] = listen.suggest(text, llm)
    return out


# ---------------------------------------------------------------- webtoon reading
MAX_IMAGE_BYTES = 8 * 1024 * 1024


@app.post("/webtoon/read")
def webtoon_read(image: UploadFile = File(...), user_id: str = Depends(current_user),
                 db: DB = Depends(get_db), llm=Depends(get_llm)):
    """Read one screenshot (or one slice of a long one). The image is not stored."""
    data = image.file.read()
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "That image is too large. Try a smaller screenshot.")
    mime = image.content_type if (image.content_type or "").startswith("image/") else "image/jpeg"
    level = _level(ensure_profile(db, user_id))
    try:
        return webtoon.read_panel(data, mime, known_lemmas_for(db, user_id, level),
                                  level_description(level), llm)
    except webtoon.OCRError as e:
        raise HTTPException(503, str(e)[:300])


class WebtoonSaveIn(BaseModel):
    kind: str = "word"                       # "word" or "line"
    korean: str = Field(min_length=1, max_length=300)
    meaning: str = Field("", max_length=300)
    line: str = Field("", max_length=300)    # the bubble it came from
    translation: str = Field("", max_length=300)


@app.post("/webtoon/save")
def webtoon_save(body: WebtoonSaveIn, user_id: str = Depends(current_user),
                 db: DB = Depends(get_db)):
    if not korean_speech.normalize(body.korean):
        raise HTTPException(400, "Nothing Korean to save.")
    is_word = body.kind == "word"
    lemmas = [body.korean] if is_word else nlp.content_lemmas(body.korean)
    row = {"user_id": user_id, "source": "webtoon",
           # one card per word: saving the same word twice doesn't duplicate it
           "item_id": f"webtoon:{body.korean}" if is_word else None,
           "front": body.korean,
           "back": body.meaning or body.translation or "(meaning to add)",
           "prior_known": False,
           "extra": {"kind": "webtoon_" + ("word" if is_word else "line"), "lemmas": lemmas,
                     "context": body.line or None, "context_translation": body.translation or None},
           "due_at": now_utc().isoformat()}
    if is_word:
        saved = db.insert("cards", row, upsert_on="user_id,item_id", ignore_duplicates=True)
    else:
        saved = db.insert("cards", row)
    return {"saved": True, "duplicate": not saved}


# ---------------------------------------------------------------- speaking practice
class SayIn(BaseModel):
    target: str = Field(min_length=1, max_length=300)
    heard: str = Field(max_length=600)
    card_id: str | None = None


class FreeIn(BaseModel):
    korean: str = Field(min_length=1, max_length=600)
    relationship: str = "friend"
    meaning: str = Field("", max_length=300)
    input: str = "voice"


def _save_attempt(db: DB, row: dict) -> None:
    try:
        db.insert("speech_attempts", row)
    except DBError as e:  # table not created yet: practice still works
        print(f"[speak] attempt not saved: {e}", flush=True)


@app.post("/speak/score")
def speak_score(body: SayIn, user_id: str = Depends(current_user), db: DB = Depends(get_db)):
    """Say it back: compare what was heard with the card's Korean."""
    result = korean_speech.score(body.target, body.heard)
    if result.get("score") is None:
        raise HTTPException(400, result.get("error", "Nothing to compare."))
    _save_attempt(db, {"user_id": user_id, "mode": "say", "input": "voice",
                       "card_id": body.card_id, "target": body.target, "heard": body.heard,
                       "score": result["score"], "result": result})
    return result


@app.post("/speak/check")
def speak_check(body: FreeIn, user_id: str = Depends(current_user), db: DB = Depends(get_db),
                llm=Depends(get_llm)):
    """Try it in Korean: correct the learner's own sentence and check its speech level."""
    if not korean_speech.normalize(body.korean):
        raise HTTPException(400, "That doesn't contain any Korean yet. Try speaking or typing in Korean.")
    relationship = body.relationship if body.relationship in RELATIONSHIPS else "friend"
    level = _level(ensure_profile(db, user_id))
    try:
        result = check_korean(body.korean, relationship, body.meaning, level_description(level),
                              llm, spoken=body.input != "typed")
    except LLMError as e:
        raise HTTPException(503, f"The tutor is busy right now. Try again in a minute. ({str(e)[:80]})")
    _save_attempt(db, {"user_id": user_id, "mode": "free",
                       "input": "typed" if body.input == "typed" else "voice",
                       "target": body.meaning or None, "heard": body.korean,
                       "score": result["score"], "result": result})
    return result


def speaking_stats(db: DB, user_id: str) -> dict:
    try:
        rows = db.select("speech_attempts", {"user_id": eq(user_id), "order": "created_at",
                                             "select": "mode,score,created_at"})
    except DBError:
        return {"available": False}
    out = {"available": True}
    for mode in ("say", "free"):
        scores = [r["score"] for r in rows if r["mode"] == mode and r["score"] is not None]
        first, last = scores[:10], scores[-10:]
        out[mode] = {"n": len(scores),
                     "first_avg": round(sum(first) / len(first)) if first else None,
                     "recent_avg": round(sum(last) / len(last)) if last else None}
    return out


# ---------------------------------------------------------------- reviews
def _card_state(c: dict) -> scheduler.CardState:
    return scheduler.CardState(
        stability=c["stability"], difficulty=c["difficulty"], reps=c["reps"],
        lapses=c["lapses"], last_review_at=parse_ts(c.get("last_review_at")),
        due_at=parse_ts(c.get("due_at")), prior_known=c["prior_known"])


DECK_NAMES = {"life": "From my day", "webtoon": "Webtoon",
              **{f"level{k}": v for k, v in irt.LEVEL_NAMES.items()}}


def retired(card: dict) -> bool:
    """Placeholder textbook cards (before the workbook vocabulary) and the removed
    'Intermediate' level stay in the database with their history, but are hidden."""
    if card.get("source") != "textbook":
        return False
    return not str(card.get("item_id") or "").startswith(TEXTBOOK_PREFIX) \
        or (card.get("extra") or {}).get("level") not in irt.LEVEL_NAMES


def deck_of(card: dict) -> str:
    if card.get("source") in ("life", "webtoon"):
        return card["source"]
    return f"level{(card.get('extra') or {}).get('level', 1)}"


@app.get("/cards/decks")
def card_decks(user_id: str = Depends(current_user), db: DB = Depends(get_db)):
    """Bundles the learner can pick in Review, with how many cards are due now."""
    sync_textbook(db, user_id)
    now = now_utc().isoformat()
    counts: dict[str, dict] = {}
    for c in db.select("cards", {"user_id": eq(user_id), "select": "source,item_id,extra,due_at", "limit": "5000"}):
        if retired(c):
            continue
        d = counts.setdefault(deck_of(c), {"due": 0, "total": 0})
        is_due = (c.get("due_at") or "") <= now
        d["total"] += 1
        d["due"] += is_due
        x = c.get("extra") or {}
        if c.get("source") == "textbook" and x.get("lesson"):
            les = d.setdefault("lessons", {}).setdefault(x["lesson"], {"lesson": x["lesson"], "title": x.get("title", ""),
                                                                       "due": 0, "total": 0})
            les["total"] += 1
            les["due"] += is_due
    order = list(DECK_NAMES)
    out = []
    for k, v in sorted(counts.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 99):
        if "lessons" in v:
            v["lessons"] = [v["lessons"][n] for n in sorted(v["lessons"])]
        out.append({"id": k, "name": DECK_NAMES.get(k, k), **v})
    return out


@app.get("/cards/due")
def due_cards(limit: int = 20, deck: str | None = None, ahead: bool = False, lessons: str | None = None,
              user_id: str = Depends(current_user), db: DB = Depends(get_db)):
    """Due cards, optionally from one bundle. `ahead` = study a bundle early:
    its soonest-due cards. Reviews are still logged and scheduled normally
    (FSRS accounts for the shorter gap), so the study data stays honest."""
    limit = min(limit, 100)
    sync_textbook(db, user_id)
    if not deck:
        rows = db.select("cards", {"user_id": eq(user_id), "due_at": f"lte.{now_utc().isoformat()}",
                                   "order": "due_at", "limit": str(limit + 60)})
        return [c for c in rows if not retired(c)][:limit]
    params = {"user_id": eq(user_id), "order": "due_at", "limit": "5000"}
    if deck in ("life", "webtoon"):
        params["source"] = eq(deck)
    else:
        params["source"] = eq("textbook")
    pick = {int(n) for n in (lessons or "").split(",") if n.strip().isdigit()}
    cards = [c for c in db.select("cards", params) if deck_of(c) == deck and not retired(c)
             and (not pick or (c.get("extra") or {}).get("lesson") in pick)]
    now = now_utc().isoformat()
    due = [c for c in cards if (c.get("due_at") or "") <= now]
    return (due or (cards if ahead else []))[:limit]


class ReviewIn(BaseModel):
    grade: int = Field(ge=1, le=4)
    channel: str = "app"


@app.post("/cards/{card_id}/review")
def review_card(card_id: str, body: ReviewIn, user_id: str = Depends(current_user),
                db: DB = Depends(get_db)):
    c = db.one("cards", {"id": eq(card_id), "user_id": eq(user_id)})
    if not c:
        raise HTTPException(404, "Card not found.")
    profile = ensure_profile(db, user_id)
    out = scheduler.review(_card_state(c), body.grade,
                           savings_multiplier=profile.get("savings_multiplier") or 2.5)
    db.insert("reviews", {
        "user_id": user_id, "card_id": card_id, "grade": body.grade,
        "recalled": body.grade >= 2, "channel": body.channel, "source": c["source"],
        "prior_known": c["prior_known"], "reps_before": c["reps"],
        "lapses_before": c["lapses"], "elapsed_days": out.elapsed_days,
        "r_fsrs": out.retrievability_before})
    st = out.state.to_row()
    st.pop("prior_known")
    db.update("cards", {"id": eq(card_id)}, st)
    return {"next_due": st["due_at"], "stability_days": round(out.state.stability, 2)}


# ---------------------------------------------------------------- stats & research
def _rate(rows: list[dict]) -> dict:
    n = len(rows)
    return {"n": n, "recall_rate": round(sum(r["recalled"] for r in rows) / n, 3) if n else None}


@app.get("/stats")
def stats(user_id: str = Depends(current_user), db: DB = Depends(get_db)):
    cards = db.select("cards", {"user_id": eq(user_id),
                                "select": "source,prior_known,reps,due_at"})
    reviews = db.select("reviews", {"user_id": eq(user_id), "order": "reviewed_at"})
    moments = db.select("moments", {"user_id": eq(user_id), "select": "status,ranker,lesson"})
    nudges = db.select("nudges", {"user_id": eq(user_id)})
    rust = db.select("rust_sessions", {"user_id": eq(user_id), "status": eq("finished"),
                                       "order": "finished_at.desc", "limit": "1"})
    now = now_utc()
    later = [r for r in reviews if r["reps_before"] > 0 and r["elapsed_days"] >= 1]
    by_source = {s: _rate([r for r in later if r["source"] == s])
                 for s in ("life", "textbook", "webtoon")}
    by_prior = {"rusty": _rate([r for r in later if r["prior_known"]]),
                "new": _rate([r for r in later if not r["prior_known"]])}
    traces = [m["lesson"].get("agent_trace", []) for m in moments
              if m.get("lesson") and m["lesson"].get("agent_trace")]
    first_ok = sum(1 for t in traces if t and not t[0]["problems"])
    final_ok = sum(1 for m in moments if (m.get("lesson") or {}).get("checks_passed"))
    hist = [{"slot": n["slot"], "responded": bool(
        n.get("opened_at") and parse_ts(n["opened_at"]) - parse_ts(n["sent_at"]) <= timedelta(hours=1))}
        for n in nudges]
    return {
        "cards": {"total": len(cards),
                  "due_now": sum(1 for c in cards if parse_ts(c["due_at"]) <= now),
                  "by_source": {s: sum(1 for c in cards if c["source"] == s)
                                for s in ("life", "textbook", "webtoon")}},
        "reviews": len(reviews),
        "retention_by_source": by_source,
        "retention_rusty_vs_new": by_prior,
        "memory_model": memory_model.evaluate([{**r} for r in reviews]),
        "agent": {"lessons": len(traces), "first_draft_passed": first_ok,
                  "passed_after_agent": final_ok},
        "moments": {s: sum(1 for m in moments if m["status"] == s)
                    for s in ("pending", "approved", "rejected", "failed")},
        "nudges": {"sent": len(nudges),
                   "response_rate_by_policy": {
                       p: _rate([{"recalled": h["responded"]} for h, n in zip(hist, nudges)
                                 if n["policy"] == p]) for p in ("bandit", "fixed")},
                   "response_rate_by_hour": bandit.response_rates(hist)},
        "rust_check": rust[0]["result"] if rust else None,
        "speaking": speaking_stats(db, user_id),
    }


@app.get("/export/reviews.csv", response_class=PlainTextResponse)
def export_reviews(user_id: str = Depends(current_user), db: DB = Depends(get_db)):
    rows = db.select("reviews", {"user_id": eq(user_id), "order": "reviewed_at"})
    buf = io.StringIO()
    cols = ["reviewed_at", "card_id", "grade", "recalled", "source", "prior_known",
            "reps_before", "lapses_before", "elapsed_days", "r_fsrs", "channel"]
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


# ---------------------------------------------------------------- notifications
class SubscriptionIn(BaseModel):
    endpoint: str
    keys: dict[str, str]


@app.get("/push/key")
def push_key():
    return {"public_key": settings.vapid_public_key}


@app.post("/push/subscribe")
def subscribe(body: SubscriptionIn, user_id: str = Depends(current_user),
              db: DB = Depends(get_db)):
    db.insert("push_subscriptions", {"user_id": user_id, "endpoint": body.endpoint,
                                     "p256dh": body.keys["p256dh"], "auth": body.keys["auth"]},
              upsert_on="endpoint")
    return {"ok": True}


@app.post("/nudges/{nudge_id}/opened")
def nudge_opened(nudge_id: str, user_id: str = Depends(current_user), db: DB = Depends(get_db)):
    db.update("nudges", {"id": eq(nudge_id), "user_id": eq(user_id), "opened_at": "is.null"},
              {"opened_at": now_utc().isoformat()})
    return {"ok": True}


def nudge_policy_for(day) -> str:
    """Alternate days: fixed schedule vs bandit, so the two can be compared fairly."""
    return "bandit" if day.toordinal() % 2 else "fixed"


@app.post("/cron/nudges")
def run_nudges(x_cron_secret: str = Header(default=""), db: DB = Depends(get_db)):
    if not settings.cron_secret or x_cron_secret != settings.cron_secret:
        raise HTTPException(403, "forbidden")
    local = datetime.now(ZoneInfo(settings.timezone))
    hour, today = local.hour, local.date()
    policy = nudge_policy_for(today)
    start_of_day = datetime.combine(today, datetime.min.time(), ZoneInfo(settings.timezone))
    sent = 0
    subs = db.select("push_subscriptions", {})
    by_user: dict[str, list[dict]] = {}
    for s in subs:
        by_user.setdefault(s["user_id"], []).append(s)
    for user_id, user_subs in by_user.items():
        history = db.select("nudges", {"user_id": eq(user_id)})
        today_count = sum(1 for n in history if parse_ts(n["sent_at"]) >= start_of_day)
        if today_count >= MAX_NUDGES_PER_DAY:
            continue
        if policy == "fixed":
            if hour not in FIXED_SLOTS:
                continue
        else:
            allowed = [s for s in bandit.SLOTS if s >= hour]
            if not allowed:
                continue
            hist = [{"slot": n["slot"], "responded": bool(
                n.get("opened_at") and parse_ts(n["opened_at"]) - parse_ts(n["sent_at"])
                <= timedelta(hours=1))} for n in history]
            rng = random.Random(f"{user_id}-{today}-{today_count}")
            if bandit.choose_slot(hist, allowed, rng) != hour:
                continue
        card = db.one("cards", {"user_id": eq(user_id), "due_at": f"lte.{now_utc().isoformat()}",
                                "order": "due_at"})
        if not card:
            continue
        nudge = db.insert("nudges", {"user_id": user_id, "card_id": card["id"],
                                     "slot": hour, "policy": policy})[0]
        for s in user_subs:
            try:
                ok = push.send(s, "다시 봄 · quick review", f"{card['front']} - remember this?",
                               url=f"/review?nudge={nudge['id']}")
                if not ok:
                    db.delete("push_subscriptions", {"id": eq(s["id"])})
            except push.PushUnavailable:
                raise HTTPException(503, "Push is not configured")
        sent += 1
    return {"sent": sent, "policy": policy, "hour": hour}
