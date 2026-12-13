import shutil

import pytest

from aina_voice.config import load_settings
from aina_kids.bible import episode_from_dict, series_from_dict

needs_espeak = pytest.mark.skipif(shutil.which("espeak-ng") is None, reason="espeak-ng not installed")

SERIES = {
    "id": "test-series",
    "title": {"en": "Test Garden", "ru": "Тестовый сад"},
    "logline": {"en": "Two friends explore a garden.", "ru": "Два друга исследуют сад."},
    "age_band": "3-5",
    "languages": ["en", "ru"],
    "world": "a small sunny garden",
    "learning_pillars": ["counting"],
    "style": {"render": "soft 3D", "lighting": "warm daylight", "palette": ["#FAF4EE", "#E6D9E7", "#254C40"],
              "camera": "eye level"},
    "characters": [
        {"id": "a", "name": {"en": "Pip", "ru": "Пип"}, "kind": "round seed", "personality": ["curious"],
         "appearance": "a round light-green seed with two tiny leaves on top and big friendly eyes",
         "proportions": "head is the whole body", "outfit": "none", "colors": ["#7FBF6A"],
         "voice": {"design_prompt": "bright young cartoon voice", "espeak_variant": "f3"}, "seed": 11},
        {"id": "b", "name": {"en": "Ola", "ru": "Ола"}, "kind": "snail", "personality": ["calm"],
         "appearance": "a small lilac snail with a spiral shell striped in cream and violet",
         "proportions": "shell twice the size of the head", "outfit": "tiny yellow scarf",
         "colors": ["#B79559"], "voice": {"espeak_variant": "m3"}, "seed": 22},
    ],
}


def make_episode(**over):
    ep = {
        "series_id": "test-series", "number": 1, "title": "Three leaves", "language": "en", "format": "shorts",
        "learning_goal": "count to three", "key_words": ["three"],
        "scenes": [
            {"id": "s1", "setting": "garden path", "characters": ["a", "b"], "action": "they find leaves",
             "duration_s": 8, "lines": [{"character": "a", "text": "Look! One, two, three leaves."},
                                        {"character": "b", "text": "Three green leaves. Three!"}]},
            {"id": "s2", "setting": "garden path", "characters": ["a", "b"], "action": "they wave",
             "duration_s": 8, "lines": [{"character": "a", "text": "Bye bye! See you soon."}]},
        ],
    }
    ep.update(over)
    return ep


@pytest.fixture
def series():
    return series_from_dict(SERIES)


@pytest.fixture
def episode():
    return episode_from_dict(make_episode())


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("AINA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("AINA_TOKEN", raising=False)
    return load_settings()
