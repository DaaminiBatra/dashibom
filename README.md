# Dashibom · 다시 봄

**다시 봄** means both *“spring again”* and *“seeing again.”* Dashibom is an AI Korean tutor
for learners coming back after a break. It works out what you still remember, then turns
moments from your own day, spoken in English, Hindi or Hinglish, into Korean at the right
politeness level. Reviews happen in short bursts on your phone and Apple Watch.

## Why I built it
I studied Korean at the Korean Cultural Centre India through *Sejong Korean 1–4*, then had
to stop when work got busy. Coming back was harder than starting: course apps restarted me
from zero, my old flashcards were a wall of overdue reviews, and nothing knew which words
had faded and which hadn't. Dashibom is the tool I wanted.

## What it does
* **Rust check**: a short adaptive test (Item Response Theory) estimates how much of each
  book you still know and builds your review plan from it.
* **Life-to-Korean**: capture a sentence by typing, voice, or your Apple Watch. A
  self-checking tutor agent writes it in Korean, verifies the speech level and the number
  of new words with a Korean morphological analyser (MeCab-ko), and revises when a check fails.
* **Rusty-aware reviews**: an FSRS scheduler extended so once-known words return faster
  (the savings effect), plus a memory model that predicts recall better than FSRS alone.
* **Listening mode**: switch it on during a conversation; a voiceprint keeps only your
  voice, and the app suggests lines you said that are worth learning in Korean.
* **Webtoon reading**: add a screenshot; a vision model reads the speech bubbles, the
  analyser marks which words you've already studied, and you tap new ones for a meaning
  (checked against the Korean learners' dictionary) and save them to review.
* **Smart reminders**: a bandit learns the hours you actually respond in.
* **A built-in study**: are words from your own life remembered better than textbook words?

Read more in [`docs/architecture.md`](docs/architecture.md).

## Stack
React + Vite PWA · FastAPI · Supabase (Postgres, Auth, RLS) · Gemini · MeCab-ko · Whisper (offline eval) ·
Web Push · Apple Shortcuts · GitHub Actions. Everything runs on free tiers.

## Repository layout
```
backend/     FastAPI app, ML components, tests (pytest)
frontend/    React PWA (with an offline demo mode)
supabase/    database schema and security policies
shortcuts/   Apple Watch shortcut setup
docs/        architecture, study design, deployment
```

## Run locally
```bash
cd backend && pip install -r requirements.txt && pytest -q && uvicorn app.main:app --reload
cd frontend && cp .env.example .env.local && npm install && npm run dev
```
