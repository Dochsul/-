import json
import shutil
import subprocess

import numpy as np
import pytest
import soundfile as sf

from aina_music import presets
from aina_music.presets import MusicRequest, build


def test_song_needs_lyrics():
    with pytest.raises(ValueError, match="lyrics"):
        build(MusicRequest(kind="song", lyrics=""))


def test_instrumental_has_no_vocals():
    s = build(MusicRequest(kind="cinematic", description="sunrise over mountains", voice="female"))
    assert s["instrumental"] is True and s["lyrics"] == "[Instrumental]" and presets.VOICES["female"] not in s["caption"]


def test_duration_fits_all_lines():
    lyr = "\n".join(f"line {i}" for i in range(12))
    s = build(MusicRequest(kind="kids_song", lyrics=lyr, duration=20, voice="child_like", language="fr"))
    assert s["duration"] >= 8 + 12 * presets.SECONDS_PER_LINE
    assert s["language"] == "fr" and "cartoon-style" in s["caption"]


def test_structure_tags_added():
    out = presets.structure("a\nb\n\nc\nd")
    assert out.startswith("[Verse 1]") and "[Chorus]" in out
    assert presets.structure("[Verse]\nx") == "[Verse]\nx"


@pytest.mark.parametrize("bad", [dict(language="de"), dict(voice="robot"), dict(kind="opera")])
def test_validation(bad):
    with pytest.raises(ValueError):
        build(MusicRequest(lyrics="la la", **bad))


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg")
def test_mux_ducks_music_under_voice(tmp_path):
    from aina_music.studio import mux_with_video
    sr = 48000
    t = np.arange(4 * sr) / sr
    sf.write(tmp_path / "m.wav", 0.3 * np.sin(2 * np.pi * 220 * t), sr)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=160x120:d=3:r=25",
                    "-f", "lavfi", "-i", "sine=f=800:d=3", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(tmp_path / "v.mp4")], check=True)
    out = mux_with_video(tmp_path / "v.mp4", tmp_path / "m.wav", tmp_path / "o.mp4")
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out)],
                                      capture_output=True, text=True).stdout)
    assert {s["codec_type"] for s in probe["streams"]} == {"video", "audio"}


def test_lyric_recall_ignores_tags_case_and_yo():
    from aina_music.qc import lyric_recall
    lyrics = "[Verse]\nОблачко грустит с утра\n[Chorus]\nСкажи другу, ты не одна"
    assert lyric_recall(lyrics, "облачко грустит с утра скажи другу ты не одна") == 1.0
    assert lyric_recall(lyrics, "аплодисменты") == 0.0
    assert 0.4 < lyric_recall(lyrics, "Облачко грустит с утра") < 0.5
    assert lyric_recall("Ёжик", "ежик") == 1.0


def test_lyric_recall_counts_sung_numbers_written_as_digits():
    from aina_music import qc
    assert qc.lyric_recall("Вдох - раз, два, три", "Вдох 1-2-3") == 1.0
    assert qc.lyric_recall("one two three", "1, 2, 3") == 1.0
