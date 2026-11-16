from app import korean_speech as ks


def test_decompose():
    assert ks.decompose("먹") == ("ㅁ", "ㅓ", "ㄱ")
    assert ks.decompose("가") == ("ㄱ", "ㅏ", "")
    assert ks.decompose("힣") == ("ㅎ", "ㅣ", "ㅎ")


def test_perfect_and_spacing_ignored():
    r = ks.score("오늘 회의가 길었어요.", "오늘회의가 길었어요")
    assert r["score"] == 100 and r["hints"] == []
    assert r["syllables_exact"] == r["syllables_total"] == 9


def test_vowel_error_named_with_tip():
    r = ks.score("먹어요", "목어요")
    assert 80 <= r["score"] < 100
    assert any("ㅓ" in h and "ㅗ" in h for h in r["hints"])


def test_aspiration_costs_less_than_unrelated_consonant():
    assert ks.syllable_cost("가", "카") < ks.syllable_cost("가", "나")
    r = ks.score("가요", "카요")
    assert any("puff of air" in h for h in r["hints"])


def test_merged_vowels_not_penalised():
    assert ks.score("네", "내")["score"] == 100


def test_dropped_batchim_and_missing_syllable():
    r = ks.score("먹었어요", "머었어")
    kinds = {o["op"] for o in r["alignment"]}
    assert "missing" in kinds or "sub" in kinds
    assert any("batchim" in h or "not heard" in h for h in r["hints"])
    assert r["score"] < 80


def test_nothing_heard_and_bad_target():
    assert ks.score("안녕하세요", "")["score"] == 0
    assert ks.score("hello", "안녕")["score"] is None
