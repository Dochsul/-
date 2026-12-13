import pytest

from aina_voice import text


def test_pause_markup_variants():
    segs = text.parse_pauses("Привет. [pause 0.8] Как дела? [пауза 500ms] Отлично [pause=2]")
    kinds = [(s.kind, s.text or s.seconds) for s in segs]
    assert kinds == [("text", "Привет."), ("pause", 0.8), ("text", "Как дела?"), ("pause", 0.5),
                     ("text", "Отлично"), ("pause", 2.0)]


def test_chunking_keeps_sentences_and_limits_length():
    sentence = "Клетчатка поддерживает здоровую микробиоту кишечника и помогает контролировать уровень сахара. "
    chunks = text.chunk_text(sentence * 20, max_chars=250)
    assert len(chunks) > 1
    assert all(len(c) <= 250 for c in chunks)
    assert all(c.endswith(".") for c in chunks)
    assert " ".join(chunks).count("Клетчатка") == 20


def test_chunking_splits_sentence_without_punctuation():
    chunks = text.chunk_text("слово " * 200, max_chars=100)
    assert all(len(c) <= 100 for c in chunks)
    assert sum(c.count("слово") for c in chunks) == 200


def test_medical_dictionary_ru():
    d = text.load_dictionary("ru")
    out = text.apply_dictionary("Норма HbA1c и витамина D3: 30 нг/мл, ЖКТ.", d)
    assert "гликированный гемоглобин" in out
    assert "дэ три" in out
    assert "нанограммов на миллилитр" in out
    assert "жэ-ка-тэ" in out


def test_dictionary_is_case_sensitive_en():
    d = text.load_dictionary("en")
    out = text.apply_dictionary("The WHO says who should take 1000 IU.", d)
    assert out == "The World Health Organization says who should take 1000 international units."


@pytest.mark.parametrize("lang,src,expected", [
    ("ru", "1 мг", "1 миллиграмм"), ("ru", "2 мг", "2 миллиграмма"), ("ru", "5 мг", "5 миллиграммов"),
    ("ru", "11 мг", "11 миллиграммов"), ("ru", "21 мкг", "21 микрограмм"), ("ru", "2,5 мг", "2,5 миллиграмма"),
    ("ru", "1000 МЕ", "1000 международных единиц"), ("ru", "5,7 ммоль/л", "5,7 миллимоля на литр"),
    ("fr", "1,5 mg", "1,5 milligramme"), ("fr", "400 UI", "400 unités internationales"),
    ("en", "1 mg", "1 milligram"), ("en", "1.5 mg", "1.5 milligrams"),
])
def test_units_agree_with_numbers(lang, src, expected):
    assert text.apply_dictionary(src, text.load_dictionary(lang)) == expected


def test_user_dictionary_overrides(tmp_path):
    (tmp_path / "fr.json").write_text('{"HbA1c": "A un C"}', encoding="utf-8")
    d = text.load_dictionary("fr", tmp_path)
    assert d["HbA1c"] == "A un C"
    assert "kcal" in d


def test_dialogue_parsing():
    lines = text.parse_dialogue("Mimo: Привет!\nBobo: Привет, Мимо!\nкак дела?\n\nMimo: Отлично.")
    assert lines == [("Mimo", "Привет!"), ("Bobo", "Привет, Мимо! как дела?"), ("Mimo", "Отлично.")]


def test_dialogue_requires_speaker_on_first_line():
    with pytest.raises(ValueError):
        text.parse_dialogue("просто текст")
