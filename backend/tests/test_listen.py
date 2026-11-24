import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import asr, listen, main, voiceprint as vp
from app.auth import current_user

from .test_api import USER, ScriptedLLM

rng = np.random.default_rng(7)


def voice(f0, formants, secs=2.5):
    """Synthetic 'speaker': harmonics at pitch f0, shaped by formants, with syllable-like pulsing."""
    t = np.arange(int(secs * vp.RATE)) / vp.RATE
    f0 = f0 + rng.normal(0, 4)
    src = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, 30))
    shape = sum(0.3 * np.sin(2 * np.pi * f * t) for f in formants)
    y = src * (1 + shape) * (np.abs(np.sin(2 * np.pi * 1.7 * t)) + 0.2)
    return (y / np.abs(y).max() * 0.5 + rng.normal(0, 0.005, len(t))).astype(np.float32)


ME = (210, [700, 1200, 2600])
OTHER = (110, [500, 1500, 2400])
GAP = np.zeros(8000, np.float32)


@pytest.fixture(scope="module")
def print_():
    return vp.enroll([voice(*ME) for _ in range(3)])


def test_wav_roundtrip_and_segments():
    x = np.concatenate([voice(*ME), GAP, voice(*ME, secs=0.5), GAP, voice(*OTHER)])
    assert len(vp.read_wav(vp.write_wav(x))) == len(x)
    segs = vp.segments(x)
    assert len(segs) == 2            # the 0.5 s blip is too short to judge
    with pytest.raises(vp.AudioError):
        vp.read_wav(b"not audio")


def test_enrol_and_keep_only_my_voice(print_):
    assert print_["clips"] == 3 and len(print_["vector"]) == vp.DIM
    mix = np.concatenate([voice(*OTHER), GAP, voice(*ME), GAP, voice(*OTHER)])
    out = vp.keep_my_speech(mix, print_)
    assert [s["kept"] for s in out["segments"]] == [False, True, False]
    assert out["kept_seconds"] == pytest.approx(2.5, abs=0.2) and out["dropped_seconds"] > 4
    with pytest.raises(vp.AudioError):
        vp.keep_my_speech(mix, {**print_, "version": 0})
    with pytest.raises(vp.AudioError):
        vp.enroll([voice(*ME)])


def test_equal_error_rate():
    assert vp.equal_error_rate([0.9, 0.8, 0.85], [0.3, 0.4, 0.2])[0] == 0
    eer, _ = vp.equal_error_rate([0.9, 0.5, 0.8], [0.6, 0.3, 0.2])
    assert 0 < eer < 0.5


def test_suggest_filters_bad_items():
    llm = ScriptedLLM([{"suggestions": [
        {"text": "I'll send the report by evening.", "relationship": "manager", "why": "work"},
        {"text": "x"}, "junk", {"text": "Let's get chai.", "relationship": "boss"}]}])
    out = listen.suggest("um so I'll send the report by evening okay and let's get chai", llm)
    assert out == [{"text": "I'll send the report by evening.", "relationship": "manager", "why": "work"},
                   {"text": "Let's get chai.", "relationship": "friend", "why": ""}]
    assert listen.suggest("hm", llm) == []


def test_listen_endpoints(monkeypatch, print_):
    main.app.dependency_overrides[current_user] = lambda: USER
    main.app.dependency_overrides[main.get_llm] = lambda: ScriptedLLM(
        [{"suggestions": [{"text": "The meeting is at three.", "relationship": "colleague"}]}])
    heard = []

    def fake_transcribe(data, suffix=".webm", language=None):
        heard.append(len(vp.read_wav(data)) / vp.RATE)
        return {"text": "the meeting is at three"}
    monkeypatch.setattr(asr, "transcribe", fake_transcribe)
    c = TestClient(main.app)
    wav = lambda x: ("a.wav", vp.write_wav(x), "audio/wav")  # noqa: E731
    try:
        r = c.post("/voice/enroll", files=[("clips", wav(voice(*ME))) for _ in range(3)])
        assert r.status_code == 200 and r.json()["clips"] == 3
        print_json = json.dumps(r.json())

        mix = np.concatenate([voice(*OTHER), GAP, voice(*ME)])
        r = c.post("/listen/chunk", files={"audio": wav(mix)}, data={"voiceprint_json": print_json}).json()
        assert r["suggestions"][0]["text"] == "The meeting is at three." and r["transcript"]
        assert heard[0] < 3.5          # only my ~2.5 s was sent to speech-to-text

        r = c.post("/listen/chunk", files={"audio": wav(voice(*OTHER))}, data={"voiceprint_json": print_json}).json()
        assert r["kept_seconds"] == 0 and r["suggestions"] == [] and len(heard) == 1  # nobody else transcribed

        bad = c.post("/listen/chunk", files={"audio": wav(mix)}, data={"voiceprint_json": "{}"})
        assert bad.status_code == 422
        assert c.post("/voice/enroll", files=[("clips", wav(voice(*ME)))]).status_code == 400
    finally:
        main.app.dependency_overrides.clear()
