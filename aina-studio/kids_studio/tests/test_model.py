import copy

import pytest

from aina_kids import concepts
from aina_kids.age import AGE_BANDS, get_band
from aina_kids.bible import episode_from_dict, scene_prompt, series_from_dict, validate_series
from aina_kids.formats import FORMATS, get_format
from conftest import SERIES, make_episode


def test_age_bands_get_gentler_for_younger():
    a, b, c = (get_band(x) for x in ("1-3", "3-5", "5-8"))
    assert a.max_words_per_sentence < b.max_words_per_sentence < c.max_words_per_sentence
    assert a.min_shot_seconds > b.min_shot_seconds > c.min_shot_seconds
    assert a.max_cuts_per_minute < b.max_cuts_per_minute < c.max_cuts_per_minute
    with pytest.raises(ValueError):
        get_band("9-12")


def test_formats_cover_15s_to_60min():
    assert min(f.min_s for f in FORMATS.values()) == 15
    assert max(f.max_s for f in FORMATS.values()) == 3600
    assert get_format("shorts").aspect == "9:16"


def test_valid_series_and_consistent_prompts(series):
    validate_series(series)
    ep = episode_from_dict(make_episode())
    p1 = scene_prompt(series, ep.scenes[0])
    p2 = scene_prompt(series, ep.scenes[1])
    # the canonical appearance text and the seed are identical in every scene
    assert series.characters[0].appearance in p1["prompt"] and series.characters[0].appearance in p2["prompt"]
    assert p1["seed"] == p2["seed"]


@pytest.mark.parametrize("mutate, msg", [
    (lambda d: d.update(id="Bad Id"), "series id"),
    (lambda d: d["characters"][0].update(appearance="green"), "too vague"),
    (lambda d: d["characters"][1].update(colors=["red"]), "bad colour"),
    (lambda d: d["characters"][1].update(voice={}), "no voice"),
    (lambda d: d["title"].pop("ru"), "title missing"),
])
def test_invalid_series(mutate, msg):
    d = copy.deepcopy(SERIES)
    mutate(d)
    with pytest.raises(ValueError, match=msg):
        validate_series(series_from_dict(d))


def test_similar_names_flags_franchises_not_originals():
    assert concepts.similar_names(["Cocomelonn"])
    assert concepts.similar_names(["Baby Sharky"])
    assert concepts.similar_names(["Peppa"])
    assert not concepts.similar_names(["Pip", "Ola", "Test Garden"])


def test_score_penalises_clashes():
    base = {"id": "x", "age_band": "3-5", "title": {"en": "Moss Lane"},
            "characters": [{"name": {"en": "Tilo"}}],
            "scores": {k: {"score": 4, "why": "."} for k in concepts.WEIGHTS}}
    clash = copy.deepcopy(base)
    clash["characters"][0]["name"]["en"] = "Bluey"
    assert concepts.score(base)["weighted_score"] == 4.0
    assert concepts.score(clash)["weighted_score"] < 4.0
