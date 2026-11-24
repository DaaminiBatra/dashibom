"""Runtime settings, read from environment variables.

Every secret lives in the hosting platform's secret settings (Render environment
variables), never in the repository.
"""
import os
from dataclasses import dataclass, field


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.environ.get(name, default).split(",") if x.strip()]


@dataclass(frozen=True)
class Settings:
    supabase_url: str = os.environ.get("SUPABASE_URL", "").rstrip("/")
    # Publishable key: used only to ask Supabase "who is this user?"
    supabase_publishable_key: str = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
    # Secret key: server-side database access. Never sent to the browser.
    supabase_secret_key: str = os.environ.get("SUPABASE_SECRET_KEY", "")
    gemini_api_key: str = os.environ.get("GEMINI_API_KEY", "")
    gemini_model: str = os.environ.get("GEMINI_MODEL", "gemini-flash-lite-latest")
    groq_api_key: str = os.environ.get("GROQ_API_KEY", "")
    groq_asr_model: str = os.environ.get("GROQ_ASR_MODEL", "whisper-large-v3-turbo")
    # Optional: Korean learners' dictionary (krdict.korean.go.kr open API).
    # Without it, lessons and webtoon glosses simply aren't dictionary-checked.
    krdict_api_key: str = os.environ.get("KRDICT_API_KEY", "")
    whisper_model: str = os.environ.get("WHISPER_MODEL", "small")
    vapid_public_key: str = os.environ.get("VAPID_PUBLIC_KEY", "")
    vapid_private_key: str = os.environ.get("VAPID_PRIVATE_KEY", "")
    vapid_subject: str = os.environ.get("VAPID_SUBJECT", "mailto:dashibom@example.com")
    cron_secret: str = os.environ.get("CRON_SECRET", "")
    allowed_origins: list[str] = field(
        default_factory=lambda: _list("ALLOWED_ORIGINS", "http://localhost:5173")
    )
    timezone: str = os.environ.get("APP_TIMEZONE", "Asia/Kolkata")


settings = Settings()
