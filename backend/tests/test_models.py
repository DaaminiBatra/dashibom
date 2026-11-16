import math
import random
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app import bandit, irt, memory_model, ranker, scheduler
from app.asr import word_error_rate

T0 = datetime(2026, 11, 1, tzinfo=timezone.utc)


# ---------------- scheduler
def test_retrievability_is_090_at_stability():
    assert scheduler.retrievability(10, 10) == pytest.approx(0.9, abs=1e-6)
    assert scheduler.retrievability(0, 5) == 1.0


def test_interval_equals_stability_at_90_percent():
    assert scheduler.interval_days(10.0) == 10


def test_good_grows_and_again_shrinks():
    c = scheduler.review(scheduler.CardState(), scheduler.GOOD, T0).state
    s1 = c.stability
    c2 = scheduler.review(c, scheduler.GOOD, T0 + timedelta(days=4)).state
    assert c2.stability > s1
    c3 = scheduler.review(c2, scheduler.AGAIN, T0 + timedelta(days=20)).state
    assert c3.stability < c2.stability and c3.lapses == 1
    assert c3.due_at - (T0 + timedelta(days=20)) == timedelta(minutes=10)


def test_savings_effect_for_prior_known_cards():
    new = scheduler.review(scheduler.CardState(), scheduler.GOOD, T0).state
    rusty = scheduler.review(scheduler.CardState(prior_known=True), scheduler.GOOD, T0,
                             savings_multiplier=2.5).state
    assert rusty.stability == pytest.approx(new.stability * 2.5)
    assert rusty.due_at > new.due_at


def test_invalid_grade():
    with pytest.raises(ValueError):
        scheduler.review(scheduler.CardState(), 5, T0)


# ---------------- IRT rust check
def test_irt_recovers_ability_roughly():
    bank = irt.load_bank()
    assert len(bank) >= 100 and {it.level for it in bank} == {1, 2, 3, 4, 5}
    rng = random.Random(0)
    true_theta = 0.5
    responses, asked = [], set()
    theta, se = 0.0, 9
    while not irt.should_stop(len(responses), se):
        it = irt.next_item(bank, asked, theta, rng)
        asked.add(it.id)
        correct = rng.random() < float(irt.p_correct(true_theta, it))
        responses.append((it, correct))
        theta, se = irt.estimate(responses)
    assert len(responses) <= irt.MAX_ITEMS
    assert abs(theta - true_theta) < 1.2


def test_irt_options_contain_answer_and_are_unique():
    bank = irt.load_bank()
    for it in bank[:20]:
        opts = irt.make_options(it, bank, random.Random(1))
        assert it.meaning in opts and len(opts) == len(set(opts)) == 4


def test_summary_levels_monotonic():
    bank = irt.load_bank()
    s = irt.summarize(bank, [], 0.0, 0.5)
    vals = [s["by_level"][l]["estimated_retained"] for l in sorted(s["by_level"])]
    assert vals == sorted(vals, reverse=True)


# ---------------- memory model
def _synthetic_reviews(n=400, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        r = float(rng.uniform(0.3, 0.99))
        life = rng.random() < 0.5
        prior = rng.random() < 0.5
        z = math.log(r / (1 - r)) + (0.8 if life else 0) + (0.5 if prior else 0)
        rows.append({"r_fsrs": r, "source": "life" if life else "textbook",
                     "prior_known": prior, "reps_before": int(rng.integers(1, 8)),
                     "lapses_before": 0, "elapsed_days": float(rng.uniform(1, 20)),
                     "recalled": rng.random() < 1 / (1 + math.exp(-z)),
                     "reviewed_at": f"2026-11-{1 + i % 28:02d}T{i % 24:02d}:00:00"})
    return rows


def test_memory_model_beats_fsrs_when_source_matters():
    res = memory_model.evaluate(_synthetic_reviews())
    assert res["status"] == "ok"
    assert res["dashibom"]["log_loss"] < res["fsrs"]["log_loss"]
    assert res["coefficients"]["source_life"] > 0


def test_memory_model_needs_data():
    assert memory_model.evaluate(_synthetic_reviews(10))["status"] == "not_enough_data"


def test_auc_basic():
    y = np.array([0, 0, 1, 1.0])
    assert memory_model.auc(y, np.array([0.1, 0.2, 0.8, 0.9])) == 1.0
    assert memory_model.auc(y, np.array([0.5, 0.5, 0.5, 0.5])) == 0.5
    assert memory_model.auc(np.array([1, 1.0]), np.array([0.2, 0.3])) is None


def test_fit_savings_multiplier_finds_boost():
    rng = random.Random(3)
    rows = []
    for _ in range(300):
        days = rng.uniform(1, 30)
        s_true = scheduler.init_stability(3) * 4.0
        rows.append({"first_grade": 3, "days_until_second": days,
                     "recalled_second": rng.random() < scheduler.retrievability(days, s_true)})
    res = memory_model.fit_savings_multiplier(rows)
    assert res["best_multiplier"] >= 3.0


# ---------------- ranker & bandit
def test_ranker_prefers_one_or_two_new_words():
    good = ranker.features({"new_words": ["회의"], "korean": "오늘 회의가 길었어요.",
                            "target_politeness": "polite", "checks_passed": True}, "colleague")
    bad = ranker.features({"new_words": list("abcde"), "korean": "x" * 120,
                           "target_politeness": "casual", "checks_passed": False}, "friend")
    assert ranker.heuristic_score(good) > ranker.heuristic_score(bad)


def test_ranker_learns_from_labels():
    rng = random.Random(0)
    rows = []
    for _ in range(60):
        n_new = rng.randint(0, 5)
        f = [float(n_new), 1.0 if n_new in (1, 2) else 0.0, 3.0, 1.0, 0.0, 1.0]
        rows.append((f, n_new in (1, 2)))
    model = ranker.train(rows)
    assert model is not None
    assert model.score([1.0, 1.0, 3.0, 1.0, 0.0, 1.0]) > model.score([5.0, 0.0, 3.0, 1.0, 0.0, 1.0])
    assert ranker.train(rows[:5]) is None


def test_bandit_converges_to_responsive_hour():
    rng = random.Random(0)
    history = [{"slot": 8, "responded": True} for _ in range(20)] + \
              [{"slot": s, "responded": False} for s in bandit.SLOTS if s != 8 for _ in range(5)]
    picks = [bandit.choose_slot(history, rng=rng) for _ in range(200)]
    assert picks.count(8) > 150


def test_wer():
    assert word_error_rate("main file bhej dungi", "main file bhej dungi") == 0
    assert word_error_rate("a b c d", "a x c") == 0.5


def test_gemini_falls_back_when_model_retired(monkeypatch):
    from app import llm

    calls = []

    class R:
        def __init__(self, code, data=None):
            self.status_code, self._d, self.text = code, data, "x"

        def json(self):
            return self._d

    def fake_post(url, json, headers, timeout):
        calls.append(url)
        if "gemini-flash-latest" in url:
            return R(200, {"candidates": [{"content": {"parts": [
                {"text": "thinking...", "thought": True}, {"text": '{"ok": true}'}]}}]})
        return R(404)

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    llm._cooldown_until.clear()
    monkeypatch.setattr(llm, "FALLBACK_MODELS", ["gemini-flash-latest"])
    out = llm.GeminiClient(api_key="k", model="gemini-2.5-flash").json("hi")
    assert out == {"ok": True}
    assert "gemini-2.5-flash:" in calls[0] and "gemini-flash-latest" in calls[1]
    # the retired model is now cooled down and tried last
    assert llm.candidate_models("gemini-2.5-flash")[-1] == "gemini-2.5-flash"


def test_gemini_skips_overloaded_model(monkeypatch):
    from app import llm

    class R:
        def __init__(self, code, data=None):
            self.status_code, self._d, self.text = code, data, "busy"

        def json(self):
            return self._d

    seen = []

    def fake_post(url, json, headers, timeout):
        seen.append(url)
        if "lite" in url:
            return R(200, {"candidates": [{"content": {"parts": [{"text": '{"ok": 1}'}]}}]})
        return R(503)

    llm._cooldown_until.clear()
    monkeypatch.setattr(llm.httpx, "post", fake_post)
    assert llm.GeminiClient(api_key="k", model="gemini-flash-latest").json("hi") == {"ok": 1}

    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: R(503))
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    import pytest
    with pytest.raises(llm.LLMError, match="busy"):
        llm.GeminiClient(api_key="k").json("hi")


def test_groq_transcription_and_fallback(monkeypatch):
    from app import asr
    from app.config import settings
    monkeypatch.setattr(asr, "ASR_ENGINE", "auto")
    object.__setattr__(settings, "groq_api_key", "gsk_test")

    class R:
        def __init__(self, code, body):
            self.status_code, self._b, self.text = code, body, "x"

        def json(self):
            return self._b

    sent = {}

    def ok(url, headers, data, files, timeout):
        sent.update(url=url, data=data)
        return R(200, {"text": " kal meeting hai ", "language": "hindi"})

    monkeypatch.setattr(asr.httpx, "post", ok)
    out = asr.transcribe(b"RIFF", ".wav")
    assert out["text"] == "kal meeting hai" and out["engine"] == "groq-whisper"
    assert "prompt" in sent["data"] and "groq.com" in sent["url"]

    asr.transcribe(b"RIFF", ".wav", language="ko")
    assert sent["data"]["language"] == "ko" and "prompt" not in sent["data"]

    monkeypatch.setattr(asr.httpx, "post", lambda *a, **k: R(500, {}))
    monkeypatch.setattr(asr, "_gemini_transcribe", lambda b, s, l=None: {"text": "via gemini"})
    assert asr.transcribe(b"RIFF", ".wav")["text"] == "via gemini"
    object.__setattr__(settings, "groq_api_key", "")


def test_gemini_billing_error_falls_back_to_groq(monkeypatch):
    from app import llm
    from app.config import settings
    llm._cooldown_until.clear()
    object.__setattr__(settings, "groq_api_key", "gsk_test")

    class R:
        def __init__(self, code, body=None):
            self.status_code, self._b, self.text = code, body, "credits depleted"

        def json(self):
            return self._b

    urls = []

    def fake_post(url, json=None, headers=None, timeout=None, **k):
        urls.append(url)
        if "googleapis" in url:
            return R(402)
        return R(200, {"choices": [{"message": {"content": '{"korean": "안녕"}'}}]})

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    assert llm.GeminiClient(api_key="k").json("hi") == {"korean": "안녕"}
    assert sum("googleapis" in u for u in urls) == 1  # stopped after the first 402
    # Gemini is now paused, so it is tried last next time
    assert all(llm._cooldown_until.get(m, 0) > 0 for m in llm.candidate_models())
    object.__setattr__(settings, "groq_api_key", "")
    llm._cooldown_until.clear()



def test_korean_spoken_in_hinglish_mode_is_retranscribed(monkeypatch):
    from app import asr
    from app.config import settings
    monkeypatch.setattr(asr, "ASR_ENGINE", "auto")
    object.__setattr__(settings, "groq_api_key", "gsk_test")

    class R:
        def __init__(self, body):
            self.status_code, self._b, self.text = 200, body, ""

        def json(self):
            return self._b

    def fake(url, headers, data, files, timeout):
        if data.get("language") == "ko":
            return R({"text": "오늘 회의가 길었어요", "language": "korean"})
        return R({"text": "oneul hoeuiga gireosseoyo", "language": "korean"})

    monkeypatch.setattr(asr.httpx, "post", fake)
    out = asr.transcribe(b"RIFF", ".wav")
    assert out["text"] == "오늘 회의가 길었어요" and out["switched_to_korean"]
    object.__setattr__(settings, "groq_api_key", "")
