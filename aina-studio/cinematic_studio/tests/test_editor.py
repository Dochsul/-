import subprocess

from aina_cine import editor


def _clip(p, color, d=1.5, s="640x360"):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={s}:d={d}:r=24", "-vf",
                    f"drawbox=c={color}:t=30", "-pix_fmt", "yuv420p", str(p)], check=True)
    return p


def _tone(p, d=4.0, f=220):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=f={f}:d={d}:sample_rate=48000",
                    "-af", "volume=-12dB", str(p)], check=True)
    return p


def test_subtitles_have_karaoke_and_pop(tmp_path):
    lines = editor.words_from_lines([(0.5, 2.0, "Мой змей летит"), (2.2, 3.5, "Спасибо, Нимбо!")])
    assert lines[0][0].start == 0.5 and abs(lines[0][-1].end - 2.0) < 1e-6
    ass = editor.subtitles(lines, tmp_path / "s.ass", size=(1080, 1920)).read_text()
    assert ass.count("Dialogue:") == 2 and "\\kf" in ass and "\\t(0,180" in ass and "Мой" in ass
    assert "PlayResY: 1920" in ass


def test_title_assemble_grade_cover_qc(tmp_path):
    t = editor.titles("ВЕТРЕНЫЙ ХОЛМ", tmp_path / "title.mp4", size=(640, 360), seconds=2.0, subtitle="эпизод 1")
    assert abs(editor.duration(t) - 2.0) < 0.15
    a, b = _clip(tmp_path / "a.mp4", "red"), _clip(tmp_path / "b.mp4", "blue")
    ass = editor.subtitles(editor.words_from_lines([(0.3, 2.0, "привет мир")]), tmp_path / "s.ass", size=(640, 360))
    out = editor.assemble([a, b], tmp_path / "out.mp4", size=(640, 360), xfade=0.5, voice=_tone(tmp_path / "v.wav"),
                          music=_tone(tmp_path / "m.wav", 6, 440), ass=ass, title=t, total=4.5)
    rep = editor.qc(out, expect_aspect="16:9")
    assert abs(rep["duration_s"] - 4.5) < 0.2 and rep["audio"]
    assert -18 <= rep["lufs"] <= -13, rep
    g = editor.grade(a, tmp_path / "g.mp4", "teal_orange")
    assert editor.duration(g) > 1.4
    c = editor.cover(out, tmp_path / "cover.png", title="Змей и облачко")
    assert c.stat().st_size > 10_000


def test_qc_flags_silence_and_aspect(tmp_path):
    a = _clip(tmp_path / "a.mp4", "red")
    rep = editor.qc(a, expect_aspect="9:16")
    assert not rep["ok"] and any("audio" in p for p in rep["problems"]) and any("aspect" in p for p in rep["problems"])


def test_infographic_requires_source_and_renders(tmp_path):
    import pytest
    from aina_cine import editor
    with pytest.raises(ValueError, match="source"):
        editor.infographic([("a", 1)], tmp_path / "x.mp4", "t", source=" ")
    out = editor.infographic([("Озвучка", 75), ("Видео", 585)], tmp_path / "bars.mp4", "Время", "замер",
                             unit=" с", size=(640, 360), seconds=2)
    assert abs(editor.duration(out) - 2) < 0.2
    ass = (tmp_path / "bars.ass").read_text(encoding="utf-8")
    assert "Источник: замер" in ass and "585 с" in ass
    editor.infographic([("сходство", 79.8)], tmp_path / "c.mp4", "t", "s", kind="counter", unit="%",
                       size=(360, 640), seconds=2)
    assert "79,8%" in (tmp_path / "c.ass").read_text(encoding="utf-8")
