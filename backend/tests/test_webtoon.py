import pytest
from fastapi.testclient import TestClient

from app import main, webtoon
from app.auth import current_user
from app.config import settings

from .fake_db import FakeDB
from .test_api import USER, ScriptedLLM


class R:
    def __init__(self, code, body=None):
        self.status_code, self._b, self.text = code, body, "x"

    def json(self):
        return self._b


def vision_ok(content):
    return R(200, {"choices": [{"message": {"content": content}}]})


@pytest.fixture
def groq_key():
    object.__setattr__(settings, "groq_api_key", "gsk_test")
    yield
    object.__setattr__(settings, "groq_api_key", "")


def test_read_bubbles_falls_back_across_models_and_filters(monkeypatch, groq_key):
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(json["model"])
        if json["model"] == webtoon.GROQ_VISION_MODELS[0]:
            return R(404)
        return vision_ok('<think>reading</think>{"bubbles": [{"text": "밥  먹었어?"}, '
                         '{"text": "♥ 123"}, {"text": "응, 먹었어."}]}')

    monkeypatch.setattr(webtoon.httpx, "post", fake_post)
    lines = webtoon.read_bubbles(b"img", "image/png")
    assert lines == ["밥 먹었어?", "응, 먹었어."]   # spaces tidied, non-Korean line dropped
    assert calls[:2] == webtoon.GROQ_VISION_MODELS[:2]


def test_read_panel_marks_known_and_new(monkeypatch, groq_key):
    monkeypatch.setattr(webtoon.httpx, "post",
                        lambda *a, **k: vision_ok('{"bubbles": [{"text": "밥 먹었어?"}, {"text": "회의가 길었어요."}]}'))
    llm = ScriptedLLM([{"translations": ["Did you eat?", "The meeting was long."],
                        "glosses": {"회의": "meeting", "길다": "to be long"}}])
    out = webtoon.read_panel(b"img", "image/png", {"밥", "먹다"}, "level 4", llm)
    first, second = out["lines"]
    assert first["translation"] == "Did you eat?"
    assert first["words"][1]["lemmas"] == ["먹다"] and first["words"][1]["new"] == []
    assert "회의" in out["new_words"] and second["words"][0]["glosses"]["회의"] == "meeting"
    assert 0 < out["known_ratio"] < 1 and out["verdict"]
    assert "회의" in llm.prompts[0] and "먹다" not in llm.prompts[0].split("know yet:")[1]


def test_read_panel_survives_gloss_failure(monkeypatch, groq_key):
    monkeypatch.setattr(webtoon.httpx, "post",
                        lambda *a, **k: vision_ok('{"bubbles": [{"text": "안녕!"}]}'))

    class Broken:
        def json(self, *a, **k):
            raise webtoon.LLMError("busy")

    out = webtoon.read_panel(b"img", "image/png", set(), "x", Broken())
    assert out["lines"][0]["text"] == "안녕!" and out["lines"][0]["translation"] == ""


def test_no_provider_raises(monkeypatch):
    object.__setattr__(settings, "gemini_api_key", "")
    with pytest.raises(webtoon.OCRError):
        webtoon.read_bubbles(b"img")


def test_cer():
    assert webtoon.cer("밥 먹었어?", "밥먹었어") == 0
    assert webtoon.cer("먹었어", "먹었서") == pytest.approx(1 / 3)


def test_webtoon_endpoints(monkeypatch, groq_key):
    db = FakeDB()
    main.app.dependency_overrides[main.get_db] = lambda: db
    main.app.dependency_overrides[main.get_llm] = lambda: ScriptedLLM(
        [{"translations": ["Did you eat?"], "glosses": {}}])
    main.app.dependency_overrides[current_user] = lambda: USER
    monkeypatch.setattr(webtoon.httpx, "post",
                        lambda *a, **k: vision_ok('{"bubbles": [{"text": "밥 먹었어?"}]}'))
    c = TestClient(main.app)
    try:
        r = c.post("/webtoon/read", files={"image": ("p.jpg", b"img", "image/jpeg")})
        assert r.status_code == 200 and r.json()["lines"][0]["text"] == "밥 먹었어?"
        s1 = c.post("/webtoon/save", json={"kind": "word", "korean": "먹다", "meaning": "to eat",
                                           "line": "밥 먹었어?"}).json()
        s2 = c.post("/webtoon/save", json={"kind": "word", "korean": "먹다", "meaning": "to eat"}).json()
        assert s1["saved"] and not s1["duplicate"] and s2["duplicate"]
        cards = db.tables["cards"]
        assert len(cards) == 1 and cards[0]["source"] == "webtoon"
        assert "먹다" in main.known_lemmas_for(db, USER, 4)
        big = b"x" * (main.MAX_IMAGE_BYTES + 1)
        assert c.post("/webtoon/read", files={"image": ("p.jpg", big, "image/jpeg")}).status_code == 413
    finally:
        main.app.dependency_overrides.clear()


# ---- krdict dictionary check -------------------------------------------------
from app import krdict, lesson  # noqa: E402

SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<channel><total>2</total>
 <item><word>배</word><word_grade>초급</word_grade>
  <sense><translation><trans_word>pear</trans_word></translation></sense></item>
 <item><word>배</word>
  <sense><translation><trans_word>boat; ship</trans_word></translation></sense></item>
 <item><word>배우</word><sense><translation><trans_word>actor</trans_word></translation></sense></item>
</channel>"""


def test_krdict_parse_keeps_homographs_and_exact_matches():
    out = krdict.parse(SAMPLE_XML, "배")
    assert out["found"] and out["meanings"] == ["pear", "boat; ship"] and out["level"] == "초급"
    assert not krdict.parse("<channel><total>0</total></channel>", "뷁")["found"]
    with pytest.raises(ValueError):
        krdict.parse("<error><error_code>020</error_code><message>bad key</message></error>", "배")


def test_krdict_is_off_without_key_and_caches_hits(monkeypatch):
    assert krdict.lookup("배") is None
    object.__setattr__(settings, "krdict_api_key", "k")
    krdict._CACHE.clear()
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append(params["q"])
        r = R(200) if params["q"] != "오류" else R(500)
        r.text = SAMPLE_XML
        return r
    monkeypatch.setattr(krdict.httpx, "get", fake_get)
    try:
        assert krdict.lookup("배")["found"] and krdict.lookup("배")["found"]
        assert calls == ["배"]                       # second call came from cache
        assert krdict.lookup("오류") is None and krdict.lookup("오류") is None
        assert calls.count("오류") == 2             # failures are retried, not cached
    finally:
        object.__setattr__(settings, "krdict_api_key", "")
        krdict._CACHE.clear()


def test_agent_sends_back_words_missing_from_dictionary():
    tools = lesson.Tools(detect_politeness=lambda k: "polite",
                         content_lemmas=lambda k: ["회의", "뷁다"] if "뷁" in k else ["회의"],
                         dictionary=lambda w: {"found": w != "뷁다", "meanings": ["meeting"]})
    llm = ScriptedLLM([{"korean": "회의가 뷁어요."}, {"korean": "회의가 길어요."}])
    out = lesson.build_lesson("long meeting", "colleague", set(), "level 3", llm, tools)
    assert "dictionary" in out.agent_trace[0]["problems"][0]
    assert out.korean == "회의가 길어요." and out.checks_passed and out.dictionary["회의"]["found"]


def test_dictionary_sense_that_fits_the_sentence_comes_first():
    hit = {"found": True, "meanings": ["smoke", "acting", "delay; postponement"]}
    out = lesson.fit_to_sentence(hit, "the meeting was postponed to tomorrow. was postponed")
    assert out["meanings"][0] == "delay; postponement" and out["matched"]
    assert not lesson.fit_to_sentence(hit, "i like rain")["matched"]


def test_review_bundles(monkeypatch):
    from datetime import timedelta
    monkeypatch.setattr(main, "sync_textbook", lambda db, user_id: None)
    db = FakeDB()
    now = main.now_utc()
    past, future = (now - timedelta(hours=1)).isoformat(), (now + timedelta(days=3)).isoformat()
    db.tables["cards"] = [
        {"id": "a", "user_id": USER, "source": "textbook", "item_id": "sj1-01-v01", "extra": {"level": 1}, "due_at": past},
        {"id": "b", "user_id": USER, "source": "textbook", "item_id": "sj2-01-v01", "extra": {"level": 2}, "due_at": future},
        {"id": "c", "user_id": USER, "source": "webtoon", "extra": {}, "due_at": past},
        {"id": "d", "user_id": USER, "source": "life", "extra": {}, "due_at": future},
    ]
    main.app.dependency_overrides[main.get_db] = lambda: db
    main.app.dependency_overrides[current_user] = lambda: USER
    c = TestClient(main.app)
    try:
        decks = {d["id"]: d for d in c.get("/cards/decks").json()}
        assert decks["webtoon"]["due"] == 1
        assert {k: decks["level2"][k] for k in ("name", "due", "total")} == {"name": "Sejong Korean 2", "due": 0, "total": 1}
        assert [d["id"] for d in c.get("/cards/decks").json()][0] == "life"
        assert [x["id"] for x in c.get("/cards/due?deck=webtoon").json()] == ["c"]
        assert c.get("/cards/due?deck=level2").json() == []
        assert [x["id"] for x in c.get("/cards/due?deck=level2&ahead=true").json()] == ["b"]
        assert {x["id"] for x in c.get("/cards/due").json()} == {"a", "c"}
    finally:
        main.app.dependency_overrides.clear()


def test_old_intermediate_cards_are_hidden():
    from datetime import timedelta
    db = FakeDB()
    past = (main.now_utc() - timedelta(hours=1)).isoformat()
    db.tables["cards"] = [
        {"id": "x", "user_id": USER, "source": "textbook", "item_id": "sj5-01-v01", "extra": {"level": 5}, "due_at": past},
        {"id": "y", "user_id": USER, "source": "textbook", "item_id": "sj4-01-v01", "extra": {"level": 4}, "due_at": past},
        {"id": "z", "user_id": USER, "source": "life", "extra": {}, "due_at": past},
    ]
    main.app.dependency_overrides[main.get_db] = lambda: db
    main.app.dependency_overrides[current_user] = lambda: USER
    c = TestClient(main.app)
    try:
        assert {x["id"] for x in c.get("/cards/due").json()} == {"y", "z"}
        assert "level5" not in {d["id"] for d in c.get("/cards/decks").json()}
    finally:
        main.app.dependency_overrides.clear()


def test_old_accounts_get_workbook_cards_once():
    from datetime import timedelta
    db = FakeDB()
    past = (main.now_utc() - timedelta(hours=1)).isoformat()
    db.tables["cards"] = [{"id": "old", "user_id": USER, "source": "textbook", "item_id": "v1-01",
                           "extra": {"level": 1}, "due_at": past}]
    main.app.dependency_overrides[main.get_db] = lambda: db
    main.app.dependency_overrides[current_user] = lambda: USER
    c = TestClient(main.app)
    try:
        decks = {d["id"]: d for d in c.get("/cards/decks").json()}
        n = len(db.tables["cards"])
        assert n == 1 + sum(1 for it in main.get_bank())          # all four books seeded (completed level 4)
        assert decks["level1"]["total"] > 150 and "old" not in {x["id"] for x in c.get("/cards/due").json()}
        c.get("/cards/decks")
        assert len(db.tables["cards"]) == n                          # only once
        card = next(x for x in db.tables["cards"] if x["item_id"] == "sj1-03-v01")
        assert card["front"] == "책상" and card["extra"]["level_name"] == "Sejong Korean 1 · Lesson 3 · 위치"
        due_now = [x for x in db.tables["cards"] if x["item_id"].startswith("sj") and x["due_at"] <= main.now_utc().isoformat()]
        assert len(due_now) < 40                                     # gradual, not a flood
    finally:
        main.app.dependency_overrides.clear()


def test_workbook_bank_shape():
    bank = main.get_bank()
    assert len(bank) > 900 and len({b.id for b in bank}) == len(bank)
    assert {(b.level, b.lesson) for b in bank if b.kind == "grammar"} >= {(1, 1), (4, 14)}
    assert all(b.meaning for b in bank)
    assert "책상" in main.textbook_lemmas(1) and "약속" in main.textbook_lemmas(1)


def test_lessons_in_bundles_and_partial_seed_is_completed():
    db = FakeDB()
    main.app.dependency_overrides[main.get_db] = lambda: db
    main.app.dependency_overrides[current_user] = lambda: USER
    c = TestClient(main.app)
    try:
        c.get("/cards/decks")
        # simulate an interrupted seed: drop all of book 4
        db.tables["cards"] = [x for x in db.tables["cards"] if not x["item_id"].startswith("sj4")]
        decks = {d["id"]: d for d in c.get("/cards/decks").json()}
        assert {"level1", "level2", "level3", "level4"} <= set(decks)
        l4 = decks["level4"]
        assert len(l4["lessons"]) == 14 and l4["lessons"][0]["title"] == "근황"
        assert sum(x["total"] for x in l4["lessons"]) == l4["total"]
        got = c.get("/cards/due?deck=level4&ahead=true&lessons=2,5&limit=100").json()
        assert got and {x["extra"]["lesson"] for x in got} <= {2, 5} and {x["extra"]["lesson"] for x in got} == {2, 5}
        assert c.get("/cards/due?deck=level4&lessons=2").json() == []     # nothing due yet without ahead
    finally:
        main.app.dependency_overrides.clear()
