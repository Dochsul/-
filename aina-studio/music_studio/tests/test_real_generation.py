"""Real ACE-Step generation. Opt-in: AINA_TEST_MUSIC=1 (needs installed weights, ~14 GB RAM on CPU)."""
import os

import pytest

from aina_music.presets import MusicRequest

pytestmark = pytest.mark.skipif(os.environ.get("AINA_TEST_MUSIC") != "1", reason="set AINA_TEST_MUSIC=1")


def test_sung_song_is_generated_and_contains_the_lyrics(tmp_path, monkeypatch):
    monkeypatch.setenv("AINA_DATA_DIR", str(tmp_path))
    from aina_music.studio import MusicStudio
    meta = MusicStudio().generate(MusicRequest(kind="kids_song", voice="female", language="en",
                                               lyrics="One, two, three, clap with me\nFour, five, six, jump with me"))
    assert meta["duration_s"] >= 10
    from faster_whisper import WhisperModel  # optional dependency for this check
    segs, _ = WhisperModel("small", device="cpu", compute_type="int8").transcribe(meta["files"]["wav"], language="en")
    heard = " ".join(s.text for s in segs).lower()
    assert "with me" in heard  # sung words are recognisable, i.e. it really sings
