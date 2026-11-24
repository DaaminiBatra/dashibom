# Dashibom architecture

## The problem

A learner who stopped studying Korean (here: after finishing Sejong Korean 1–4 at KCCI)
is neither a beginner nor where they left off. Course apps restart them from zero; flashcard
apps bury them in overdue reviews; reading apps ask them to mark what they know, which they
can't judge after a gap. And with a full-time job, study has to fit into metro rides.

## System overview

```
 iPhone (PWA) ─┐                        ┌─ Gemini (lessons + speech-to-text)
 Apple Watch  ─┼─► FastAPI backend ─────┼─ MeCab-ko (Korean morphology)
 (Shortcut)    │   (Render, free)       ├─ Supabase Auth (login check)
               │          │             └─ Web Push (reminders)
               └──────────┴──► Supabase Postgres (+ Auth, Row Level Security)
                                   ▲
              GitHub Actions ──────┘ hourly: /cron/nudges
```

* **Frontend**: React + Vite, installable as a home-screen web app with offline cache
  and push notifications (`frontend/`). A demo mode runs fully in the browser.
* **Backend**: FastAPI (`backend/app/`). All writes go through it; the browser can only
  read its own rows (RLS).
* **Database**: Supabase Postgres (`supabase/migrations/0001_init.sql`).

## ML / AI components

| Component | File | Method | How it is evaluated |
|---|---|---|---|
| Rust check | `irt.py` | 3PL Item Response Theory, Bayesian (EAP) ability estimate, maximum-information item selection | Agreement of a ~25-question estimate with a full-bank test; per-book retention |
| Scheduler | `scheduler.py` | FSRS-4.5 baseline + **rusty-aware** initial stability for once-known items (savings effect) | `fit_savings_multiplier`: does a multiplier > 1 predict second reviews better? |
| Memory model | `memory_model.py` | Logistic regression over FSRS retrievability + prior-known, source, history | Log loss and AUC vs plain FSRS on time-ordered held-out reviews |
| Lesson agent | `lesson.py` | LLM draft → tool checks (MeCab-ko speech-level detection, new-word budget) → targeted revision, up to 2 loops | First-draft pass rate vs after-agent pass rate; human rating of a sample |
| Listening mode | `voiceprint.py`, `listen.py` | Energy VAD → MFCC voiceprint (mean/std of cepstra + deltas, cosine to an enrolled average, threshold set from enrolment) keeps only the learner's speech → Whisper → LLM suggests learnable lines, learner approves | Equal error rate and false-accept / false-reject at the app's threshold on labelled clips (`ml/speaker_eval.py`); approval rate of suggestions |
| Dictionary check | `krdict.py` | Non-LLM verification: every new word the tutor or reader produces is looked up in the National Institute of Korean Language learners' dictionary (한국어기초사전); a non-headword is sent back to the agent | Share of LLM new words that are real headwords, before vs after the check |
| Webtoon reader | `webtoon.py` | Vision LLM OCR (Qwen on Groq, Gemini fallback) → MeCab-ko lemmas → known/new marking against the learner's cards → batched glosses + translations | Character error rate vs hand-typed panels (`ml/ocr_eval.py`); known-word ratio vs self-rated difficulty |
| Moment ranker | `ranker.py` | Heuristic → logistic regression on the learner's approve/skip decisions | Precision of top-ranked moments, heuristic vs learned |
| Reminder timing | `bandit.py` | Thompson sampling over hours of the day | Open-within-an-hour rate, bandit days vs fixed-schedule days (alternating) |
| Say it back | `korean_speech.py` | Korean ASR (Whisper, mistakes kept) → syllable alignment by weighted edit distance with jamo-level costs (plain/tense/aspirated families, merged ㅐ/ㅔ) → score + targeted hints | Correlation of scores with a Korean speaker's ratings on a sample; score trend over time |
| Try it in Korean | `speech_check.py` | LLM correction + tool verification: analyser checks the learner's speech level (adds missed politeness errors) and the correction's speech level (sends back once if wrong) | Agreement with a Korean speaker on error labels; how often the verifier caught the LLM |
| Speech-to-text | `asr.py` | Whisper Large v3 Turbo on Groq (fast, per-second billing) with Gemini as fallback; Whisper (and a LoRA fine-tune on own Hinglish notes) evaluated offline on Kaggle | Word error rate: Apple dictation vs Gemini vs Whisper vs fine-tuned Whisper |

## The study: does your own life help you remember?

Hypothesis (self-reference effect): Korean learned from moments in the learner's own day
is recalled better than textbook items at the same delay.

Design choices that keep the comparison fair:

* **Scheduling never depends on source.** Life and textbook cards follow identical rules,
  so retention differences are not caused by different review intervals.
* Every review stores the FSRS prediction made *before* answering (`reviews.r_fsrs`), so
  recall can be compared at matched predicted difficulty, and the memory model's
  `source_life` coefficient estimates the effect while controlling for delay and history.
* Reminder policy alternates by day (fixed vs bandit) for an unconfounded comparison.

Limitations (to state honestly): small pilot (the author plus a handful of testers);
life sentences are personally chosen and may differ in difficulty from textbook items;
recall is self-graded.

## Textbook data

The rust check and the textbook review bundles use the core vocabulary and grammar
of the **old-edition Sejong Korean 1–4** (National Institute of Korean Language,
2013–2014), the books the author studied at KCCI. They were extracted from the
lesson summary pages of the four companion workbooks (익힘책): 54 lessons,
866 vocabulary items and 104 grammar points, each tagged with book, lesson and
topic (`backend/data/item_bank.json`). English glosses come from a learner-made
flashcard list, corrected by hand; layout and spelling errors in the source
were fixed during extraction (e.g. 방이 밟다 → 밝다).

Before making this repository public, check whether the vocabulary list may be
redistributed; if not, keep `item_bank.json` private and ship a small sample.

## Privacy

* Audio is transcribed and deleted immediately; only text is stored.
* Listening mode switches itself off after 3 minutes and shows a visible indicator.
  Stretches that don't match the learner's voiceprint are dropped before
  speech-to-text, so other people's words are never transcribed. The voiceprint
  is kept on the learner's phone, not on the server. Limit: an MFCC voiceprint is
  much weaker than a neural speaker model, so a similar voice can occasionally pass.
* Row Level Security on every table; the browser can read only its own rows; push
  subscriptions are backend-only.
* Webtoon screenshots are read in memory and discarded; only words you choose to save
  are stored. Screenshots used for the OCR evaluation stay on the learner's machine.
* The watch key is stored only as a SHA-256 hash.
* Learners can export or delete all their data from Settings.

## Hosting note

The free Render tier has 512 MB of memory. The Kiwi analyser needs ~450 MB, so the server
uses MeCab-ko (~30 MB) and falls back to Kiwi only where memory allows
(`KOREAN_ANALYZER=kiwi`). Both produce Sejong-style tags (EF, EP, NNG, VV...), so the checks
are identical.

## Speaking practice: honest limits

The "say it back" score measures intelligibility: whether a speech recogniser heard the
intended syllables. It is not an accent score, and recognisers sometimes autocorrect small
slips. The recogniser is never told the target sentence, so it cannot be biased toward it.
