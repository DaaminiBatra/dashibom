# Dashibom · 다시 봄

**다시 봄** means both *“spring again”* and *“seeing again.”* Dashibom is an AI Korean tutor
for learners coming back after a break. It works out what you still remember, then turns
moments from your own day, spoken in English, Hindi or Hinglish, into Korean at the right
politeness level. Reviews happen in short bursts on your phone and Apple Watch.

**Live:** https://dashibom.vercel.app · tap **Try the demo** to explore with sample data, no account needed.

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
* **Speaking practice**: say a card out loud and get a syllable-level score with targeted
  hints, or say something new in Korean and the tutor corrects grammar and politeness.
* **Rusty-aware reviews**: an FSRS scheduler extended so once-known words return faster
  (the savings effect), plus a memory model that predicts recall better than FSRS alone.
* **Listening mode**: switch it on during a conversation; a voiceprint keeps only your
  voice, and the app suggests lines you said that are worth learning in Korean.
* **Webtoon reading**: add a screenshot; a vision model reads the speech bubbles, the
  analyser marks which words you've already studied, and you tap new ones for a meaning
  (checked against the Korean learners' dictionary) and save them to review.
* **Review by bundle**: everything due, or one source at a time: your own life, webtoons,
  or a single Sejong Korean book, with every textbook card tagged by book and lesson.
* **Smart reminders**: a bandit learns the hours you actually respond in.
* **A built-in study**: are words from your own life remembered better than textbook words?

Read more in [`docs/architecture.md`](docs/architecture.md).

## How it's evaluated
Every model is compared against a baseline on real use, not just demoed:

| Question | Method | Status |
|---|---|---|
| Does the memory model predict recall better than FSRS? | Log loss and AUC on time-ordered held-out reviews (`ml/evaluate.py`) | Pilot in progress |
| Are once-known words relearned faster (savings effect)? | Fitted savings multiplier on second reviews | Pilot in progress |
| Are words from my own life remembered better than textbook words? | Retention by card source, same scheduler for both | Pilot in progress |
| Does the self-checking agent beat a single LLM call? | First-draft vs final pass rate on speech level and meaning, from the agent trace | Logged per lesson |
| Do learned reminder times beat a fixed schedule? | Open rate, bandit days vs fixed days (alternating) | Pilot in progress |
| How accurate are webtoon OCR and the voice filter? | Character error rate (`ml/ocr_eval.py`); equal error rate (`ml/speaker_eval.py`) | Scripts ready |

Honest limits are written down where they apply: the speaking score measures
intelligibility, not accent; the voiceprint is a classical MFCC model, not a neural
speaker model. See [`docs/architecture.md`](docs/architecture.md).

## Stack
React + Vite PWA · FastAPI · Supabase (Postgres, Auth, RLS) · Groq (Whisper Large v3 Turbo,
gpt-oss, Qwen vision) with Gemini as fallback · MeCab-ko · NIKL learners' dictionary API ·
Web Push · Apple Shortcuts · GitHub Actions. Runs on free tiers.

## Data
Textbook vocabulary and grammar come from my KCCI course materials: the
*Sejong Korean 1–4* workbooks (© King Sejong Institute Foundation), 54 lessons. Your own
moments, reviews and voice sample belong to you: export or delete them from Settings.

## Next steps
* Fine-tune Whisper (LoRA) on my own Hinglish voice notes and compare word error rate.
* Replace the MFCC voiceprint with a neural speaker embedding.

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
