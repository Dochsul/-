import subprocess

import pytest

from aina_kids import safety
from aina_kids.bible import episode_from_dict
from conftest import make_episode


def _ep(text, lang="en", **kw):
    e = make_episode(language=lang, **kw)
    e["scenes"][0]["lines"][0]["text"] = text
    return episode_from_dict(e)


def codes(rep):
    return {i.code for i in rep.issues}


def test_clean_script_passes(series, episode):
    rep = safety.check_script(series, episode)
    assert rep.ok, rep.to_dict()


@pytest.mark.parametrize("text, lang", [
    ("Take the knife and play.", "en"), ("Возьми нож и играй.", "ru"), ("Prends le couteau.", "fr"),
    ("Let's buy Nutella today, three jars!", "en"),
])
def test_danger_and_brands_are_errors(series, text, lang):
    if lang == "fr":
        series.languages.append("fr"); series.title["fr"] = "T"
        for c in series.characters:
            c.name["fr"] = c.name["en"]
    rep = safety.check_script(series, _ep(text, lang))
    assert not rep.ok
    assert codes(rep) & {"unsafe_theme", "advertising"}


@pytest.mark.parametrize("text, lang", [
    ("Моя кровать и красный дракон, три ножки.", "ru"),
    ("A healthy diet, three apples.", "en"),
])
def test_no_false_positives(series, text, lang):
    rep = safety.check_script(series, _ep(text, lang))
    assert "unsafe_theme" not in codes(rep), rep.to_dict()


def test_too_long_for_format_and_pacing(series):
    e = make_episode()
    e["scenes"][0]["duration_s"] = 400
    e["scenes"][1]["shots"] = 10
    e["scenes"][1]["duration_s"] = 5
    rep = safety.check_script(series, episode_from_dict(e))
    assert not rep.ok


def test_unknown_character_is_error(series):
    e = make_episode()
    e["scenes"][0]["lines"][0]["character"] = "narrator"
    assert not safety.check_script(series, episode_from_dict(e)).ok


def test_flash_counter():
    calm = [100.0] * 50
    flashing = [20.0 if (i // 2) % 2 else 200.0 for i in range(50)]  # 6 transitions/s at 25 fps
    assert safety.count_flash_windows(calm, 25)[0] == 0
    assert safety.count_flash_windows(flashing, 25)[0] > 0


def _make(path, src):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", src, "-f", "lavfi", "-i",
                    "sine=f=440:d=4", "-t", "4", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-shortest",
                    str(path)], check=True)


def test_check_video_flags_strobe(tmp_path):
    calm, strobe = tmp_path / "calm.mp4", tmp_path / "strobe.mp4"
    _make(calm, "color=c=0x88AA88:s=320x240:d=4:r=25")
    _make(strobe, "color=c=white:s=320x240:d=4:r=25,geq=lum='if(mod(floor(N/2),2),16,235)':cb=128:cr=128")
    assert "flashing" not in codes(safety.check_video(calm, "3-5"))
    rep = safety.check_video(strobe, "3-5")
    assert "flashing" in codes(rep) and not rep.ok
