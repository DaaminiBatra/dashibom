# Deploying Dashibom (all free tiers)

## 1. Database (Supabase)
1. Supabase → `dashibom` project → **SQL Editor** → New query.
2. Paste all of `supabase/migrations/0001_init.sql` → **Run**.
3. Later, after step 3: **Authentication → URL Configuration** → set **Site URL** to the
   Vercel address so email-confirmation links open the app.

## 2. Backend (Render, free web service)
1. render.com → **New → Blueprint** → choose the `DaaminiBatra/dashibom` repo.
   Render reads `render.yaml` and proposes a free web service called `dashibom-api`.
2. It asks for the values marked secret. Paste:

| Name | Value |
|---|---|
| `SUPABASE_SECRET_KEY` | the `sb_secret_...` key (Supabase → Project Settings → API Keys) |
| `GEMINI_API_KEY` | the Dashibom Gemini key |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | generated push keys |
| `CRON_SECRET` | generated random string |
| `ALLOWED_ORIGINS` | the Vercel address, e.g. `https://dashibom.vercel.app` (update after step 3) |

3. **Apply**. When the build finishes, open `https://dashibom-api.onrender.com/health`
   (Render shows the exact address). It should say `{"ok":true,...}`.

## 3. Frontend (Vercel)
1. Vercel → **Add New → Project** → import `DaaminiBatra/dashibom`.
2. **Root Directory**: `frontend`. Framework: Vite.
3. Environment variables: `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`,
   `VITE_API_URL` (the Render address). Deploy.
4. Put the Vercel address into Render's `ALLOWED_ORIGINS` and Supabase's Site URL.

## 4. Hourly reminders (GitHub Actions)
GitHub repo → **Settings → Secrets and variables → Actions** → add
`DASHIBOM_API_URL` (Render address) and `DASHIBOM_CRON_SECRET` (same as `CRON_SECRET`).
The hourly call also keeps the free server from sleeping too long.

## 5. On the iPhone
Open the Vercel address in Safari → Share → **Add to Home Screen** → open it from the
home screen → Settings → **Turn on reminders**. Then set up the watch shortcut
(`shortcuts/apple-watch.md`).

## Free-tier notes
* Render's free service sleeps after ~15 minutes idle; the first request then takes
  up to a minute. The app shows a "waking up" message.
* Supabase pauses projects after about a week with no activity.
* Gemini free tier has daily limits; failed lessons are saved and can be retried.
* `backend/Dockerfile` is kept for hosts with more memory (e.g. a paid Hugging Face Space).
