import pytest
from fastapi.testclient import TestClient

from app import lesson, main
from app.auth import current_user
from app.korean_nlp import detect_politeness, content_lemmas

from .fake_db import FakeDB

USER = "11111111-1111-1111-1111-111111111111"


class ScriptedLLM:
    """Returns pre-written drafts in order, recording prompts."""
    def __init__(self, drafts):
        self.drafts, self.prompts = list(drafts), []

    def json(self, prompt, temperature=0.4):
        self.prompts.append(prompt)
        return self.drafts.pop(0)


def draft(korean, meaning="It was a long meeting today."):
    return {"korean": korean, "romanization": "-", "meaning": meaning,
            "parts": [{"korean": korean, "meaning": meaning}], "mnemonic": "m", "note": "n"}


@pytest.fixture
def client():
    db = FakeDB()
    llm_holder = {"llm": ScriptedLLM([])}
    main.app.dependency_overrides[main.get_db] = lambda: db
    main.app.dependency_overrides[main.get_llm] = lambda: llm_holder["llm"]
    main.app.dependency_overrides[current_user] = lambda: USER
    c = TestClient(main.app)
    c.db, c.llm_holder = db, llm_holder
    yield c
    main.app.dependency_overrides.clear()


# ---------------- Korean NLP + agent
def test_politeness_detection():
    assert detect_politeness("오늘 회의가 길었어요.") == "polite"
    assert detect_politeness("회의를 시작하겠습니다.") == "formal"
    assert detect_politeness("밥 먹었어?") == "casual"
    assert "회의" in content_lemmas("오늘 회의가 길었어요.")
    assert "먹다" in content_lemmas("밥 먹었어?")


def test_agent_revises_wrong_politeness():
    llm = ScriptedLLM([draft("오늘 회의가 길었어."), draft("오늘 회의가 길었어요.")])
    L = lesson.build_lesson("aaj meeting bahut lambi thi", "colleague",
                            {"오늘", "회의", "길다"}, "level 4", llm)
    assert L.checks_passed and L.korean == "오늘 회의가 길었어요."
    assert len(L.agent_trace) == 2 and L.agent_trace[0]["problems"]
    assert "speech level" in llm.prompts[1].lower()


def test_agent_formal_for_manager_and_new_word_budget():
    llm = ScriptedLLM([draft("오늘 회의가 길었어요.")] * 3)
    L = lesson.build_lesson("long meeting", "manager", {"오늘", "회의", "길다"}, "x", llm)
    assert L.target_politeness == "formal" and not L.checks_passed
    assert len(L.agent_trace) == lesson.MAX_REVISIONS + 1


# ---------------- API flows
def test_setup_and_profile(client):
    r = client.post("/me/setup", json={"completed_level": 4, "gap_months": 18, "consent": True})
    assert r.status_code == 200
    me = client.get("/me").json()
    assert me["completed_level"] == 4 and me["consent_at"]
    assert client.post("/me/setup", json={"consent": False}).status_code == 400


def test_rust_check_runs_to_completion_and_seeds_cards(client):
    client.post("/me/setup", json={"completed_level": 4, "consent": True})
    r = client.post("/rustcheck/start").json()
    sid, item = r["session_id"], r["item"]
    bank = {it.id: it for it in main.get_bank()}
    for step in range(40):
        it = bank[item["id"]]
        choice = it.meaning if it.level <= 3 else None  # knows books 1-3, forgot 4
        res = client.post(f"/rustcheck/{sid}/answer", json={"item_id": it.id, "choice": choice}).json()
        if res["done"]:
            break
        item = res["item"]
    assert res["done"] and res["cards_created"] > 100
    lv = res["result"]["by_level"]
    assert lv["1"]["estimated_retained"] > lv["4"]["estimated_retained"]
    cards = client.db.tables["cards"]
    assert all(c["prior_known"] == (c["extra"]["level"] <= 4) for c in cards)
    # answering again is rejected
    assert client.post(f"/rustcheck/{sid}/answer",
                       json={"item_id": item["id"], "choice": None}).status_code == 404


def test_moment_to_card_to_review(client):
    client.post("/me/setup", json={"completed_level": 4, "consent": True})
    client.llm_holder["llm"] = ScriptedLLM([draft("오늘 회의가 길었어요.")])
    m0 = client.post("/moments", json={"text": "aaj meeting lambi thi",
                                       "relationship": "colleague"}).json()
    assert m0["lesson"] is None  # returned instantly, lesson made in background
    m = client.get(f"/moments/{m0['id']}").json()
    assert m["status"] == "pending" and m["lesson"]["checks_passed"]
    assert "llm_ms" in m["lesson"]["agent_trace"][0]
    assert 0 <= m["rank_score"] <= 1 and m["ranker"] == "heuristic"
    assert client.get("/moments").json()[0]["id"] == m["id"]

    d = client.post(f"/moments/{m['id']}/decision", json={"approve": True}).json()
    card = d["card"]
    assert card["source"] == "life" and card["extra"]["context"] == "aaj meeting lambi thi"
    due = client.get("/cards/due").json()
    assert any(c["id"] == card["id"] for c in due)
    rv = client.post(f"/cards/{card['id']}/review", json={"grade": 3}).json()
    assert rv["stability_days"] > 0
    assert client.db.tables["reviews"][0]["source"] == "life"
    stats = client.get("/stats").json()
    assert stats["cards"]["by_source"]["life"] == 1 and stats["agent"]["lessons"] == 1
    csv_text = client.get("/export/reviews.csv").text
    assert csv_text.startswith("reviewed_at,card_id,grade")


def test_llm_failure_saves_moment_as_failed(client):
    class Broken:
        def json(self, *a, **k):
            raise main.LLMError("quota")
    client.llm_holder["llm"] = Broken()
    m = client.post("/moments", json={"text": "hello there", "relationship": "friend"}).json()
    m = client.get(f"/moments/{m['id']}").json()
    assert m["status"] == "failed" and "quota" in m["lesson"]["error"]
    # approving a failed moment is refused; retry resets it
    assert client.post(f"/moments/{m['id']}/decision", json={"approve": True}).status_code == 400
    client.llm_holder["llm"] = ScriptedLLM([draft("밥 먹었어?", "Did you eat?")])
    client.post(f"/moments/{m['id']}/retry")
    assert client.get(f"/moments/{m['id']}").json()["lesson"]["korean"] == "밥 먹었어?"


def test_watch_shortcut_capture(client):
    client.post("/me/setup", json={"completed_level": 4, "consent": True})
    token = client.post("/me/capture-token").json()["token"]
    client.llm_holder["llm"] = ScriptedLLM([draft("밥 먹었어?", "Did you eat?")])
    main.app.dependency_overrides.pop(current_user)
    r = client.post("/capture/shortcut", headers={"X-Capture-Token": token},
                    json={"text": "khaana kha liya?", "relationship": "Sibling"})
    assert r.status_code == 200 and r.text.startswith("Saved!")
    saved = client.db.tables["moments"][0]
    assert saved["capture_channel"] == "watch" and saved["lesson"]["korean"] == "밥 먹었어?"
    bad = client.post("/capture/shortcut", headers={"X-Capture-Token": "nope"},
                      json={"text": "hello"})
    assert bad.status_code == 401


def test_cron_requires_secret(client):
    assert client.post("/cron/nudges").status_code == 403


def test_delete_my_data(client):
    client.post("/me/setup", json={"completed_level": 4, "consent": True})
    client.llm_holder["llm"] = ScriptedLLM([draft("오늘 회의가 길었어요.")])
    client.post("/moments", json={"text": "meeting", "relationship": "colleague"})
    client.delete("/me/data")
    assert client.db.tables["moments"] == []


def test_transcribe_runs_and_reports(client, monkeypatch):
    from app import asr
    seen = {}

    def fake(data, suffix=".webm", language=None):
        seen["suffix"], seen["n"] = suffix, len(data)
        return {"text": "kal meeting hai", "engine": "gemini"}

    monkeypatch.setattr(asr, "transcribe", fake)
    r = client.post("/transcribe", files={"audio": ("note.wav", b"RIFF0000WAVE", "audio/wav")})
    assert r.status_code == 200 and r.json()["text"] == "kal meeting hai"
    assert seen == {"suffix": ".wav", "n": 12}


def test_say_it_back_scores_and_saves(client):
    r = client.post("/speak/score", json={"target": "밥 먹었어?", "heard": "밥 목었어"})
    assert r.status_code == 200
    body = r.json()
    assert 60 < body["score"] < 100 and body["hints"]
    assert client.db.tables["speech_attempts"][0]["mode"] == "say"
    assert client.post("/speak/score", json={"target": "hello", "heard": "x"}).status_code == 400


def test_free_check_adds_politeness_error_and_fixes_correction(client):
    client.post("/me/setup", json={"completed_level": 4, "consent": True})
    first = {"understood_as": "I want to eat spicy food.", "is_correct": True,
             "corrected": "매운 음식 먹고 싶어.", "natural": "매운 거 먹고 싶어.",
             "errors": [], "praise": "Good word order", "score": 95}
    fixed = {**first, "corrected": "매운 음식 먹고 싶습니다.", "natural": "매운 음식을 먹고 싶습니다."}
    client.llm_holder["llm"] = ScriptedLLM([first, fixed])
    r = client.post("/speak/check", json={"korean": "매운 음식 먹고 싶어", "relationship": "manager",
                                          "meaning": "I want spicy food"}).json()
    assert r["your_politeness"] == "casual" and r["target_politeness"] == "formal"
    assert any(e["type"] == "politeness" for e in r["errors"])  # checker added it
    assert r["score"] <= 80 and not r["is_correct"]
    assert r["corrected"].endswith("습니다.")  # agent fixed the LLM's correction
    assert len(r["agent_trace"]) == 2
    stats = client.get("/stats").json()["speaking"]
    assert stats["free"]["n"] == 1


def test_free_check_rejects_non_korean(client):
    assert client.post("/speak/check", json={"korean": "hello"}).status_code == 400



def test_relationship_labels_from_shortcut():
    assert main.normalize_relationship("Elder in family") == "family_elder"
    assert main.normalize_relationship("Myself") == "self"
    assert main.normalize_relationship(" Manager ") == "manager"
    assert main.normalize_relationship(None) == "friend"


def test_agent_keeps_meaning_and_best_attempt():
    # first draft right level; later drafts drift: the first must be kept
    llm = ScriptedLLM([draft("아버지가 매일 신문을 읽어.", "My father reads the newspaper every day."),
                       draft("아빠가 책 읽어", "Dad reads a book."),
                       draft("아빠가 책 읽어요", "Dad reads a book.")])
    L = lesson.build_lesson("My father reads newspaper every day", "friend", set(), "x", llm)
    assert L.korean == "아버지가 매일 신문을 읽어." and L.chosen_step == 0
    assert L.politeness == "casual"


def test_casual_without_full_stop_detected():
    assert detect_politeness("아빠가 책 읽어") == "casual"
    assert detect_politeness("매운 음식 먹고 싶어") == "casual"
    assert detect_politeness("오늘 회의가 길었어요") == "polite"
