# Deploying Dashibom (all free tiers)

## 1. Database (Supabase)
1. Supabase → your `dashibom` project → **SQL Editor** → New query.
2. Paste all of `supabase/migrations/0001_init.sql` → **Run**.
3. **Authentication → URL Configuration**: set **Site URL** to the Vercel address
   (step 3) so email-confirmation links open the app.

## 2. Backend (Hugging Face Space)
1. huggingface.co → **New Space** → name `dashibom-api`, SDK **Docker** (blank template),
   hardware **CPU basic (free)**, visibility **Public** (the API itself checks every login).
2. Space → **Settings → Variables and secrets**, add as *secrets*:

| Name | Value |
|---|---|
| `SUPABASE_URL` | `https://buiwppkcbotaeczwcdva.supabase.co` |
| `SUPABASE_PUBLISHABLE_KEY` | the `sb_publishable_...` key |
| `SUPABASE_SECRET_KEY` | the `sb_secret_...` key (Supabase → Project Settings → API Keys) |
| `GEMINI_API_KEY` | the Dashibom Gemini key |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | generated push keys |
| `CRON_SECRET` | generated random string |
| `ALLOWED_ORIGINS` | the Vercel address, e.g. `https://dashibom.vercel.app` |

3. The contents of `backend/` are pushed to the Space's git repo; it builds automatically.
   API address: `https://<hf-username>-dashibom-api.hf.space` (check `/health`).

## 3. Frontend (Vercel)
1. Vercel → **Add New → Project** → import `DaaminiBatra/dashibom`.
2. **Root Directory**: `frontend`. Framework: Vite.
3. Environment variables: `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`,
   `VITE_API_URL` (the Space address). Deploy.

## 4. Hourly reminders (GitHub Actions)
GitHub repo → **Settings → Secrets and variables → Actions** → add
`DASHIBOM_API_URL` (Space address) and `DASHIBOM_CRON_SECRET` (same as `CRON_SECRET`).

## 5. On the iPhone
Open the Vercel address in Safari → Share → **Add to Home Screen** → open from the
home screen → Settings → **Turn on reminders**. Then set up the watch shortcut
(`shortcuts/apple-watch.md`).

## Free-tier notes
* The Space sleeps after inactivity; the first request may take ~30–60 s to wake it.
* Supabase pauses projects after about a week with no activity.
* Gemini free tier has daily limits; failed lessons are saved and can be retried.
