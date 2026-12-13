import json
import subprocess

from aina_kids import metadata
from aina_kids.cli import main
from aina_kids.produce import produce
from aina_voice.pipeline import Studio
from conftest import SERIES, make_episode, needs_espeak
from aina_kids.bible import episode_from_dict, series_from_dict


@needs_espeak
def test_end_to_end_animatic(tmp_path, settings):
    s, e = series_from_dict(SERIES), episode_from_dict(make_episode())
    rep = produce(s, e, out_root=tmp_path / "out", studio=Studio(settings))
    assert rep["status"].startswith("animatic_ready"), json.dumps(rep, indent=1, default=str)
    assert set(rep["draft_voices"]) == {"a", "b"}      # no neural TTS in the test env -> marked as draft
    out = tmp_path / "out" / "test-series" / "ep001_en"
    for f in ("animatic.mp4", "subtitles.srt", "dialogue.wav", "timeline.json", "metadata.json", "report.json"):
        assert (out / f).exists(), f
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json",
                                       str(out / "animatic.mp4")], capture_output=True, text=True).stdout)
    kinds = {st["codec_type"] for st in probe["streams"]}
    assert kinds == {"video", "audio", "subtitle"}
    v = next(st for st in probe["streams"] if st["codec_type"] == "video")
    assert (v["width"], v["height"]) == (1080, 1920)
    assert abs(float(probe["format"]["duration"]) - rep["timeline"]["duration_s"]) < 0.6
    assert rep["timeline"]["duration_s"] >= 14
    assert "Look! One, two, three leaves." in (out / "subtitles.srt").read_text()
    meta = json.loads((out / "metadata.json").read_text())
    assert meta["made_for_kids"] is True and len(meta["title"]) <= 100


def test_metadata_without_timeline(series, episode):
    m = metadata.build(series, episode)
    assert m["made_for_kids"] is True
    assert "count to three" in m["description"]


def test_cli_check(tmp_path, capsys):
    sp, ep = tmp_path / "s.json", tmp_path / "e.json"
    sp.write_text(json.dumps(SERIES)); ep.write_text(json.dumps(make_episode()))
    assert main(["check", str(sp), str(ep)]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert main(["bands"]) == 0


@needs_espeak
def test_sung_song_replaces_spoken_placeholder(tmp_path, settings):
    import numpy as np
    from aina_kids import animatic
    d = make_episode()
    d["scenes"][0]["song"] = "[Verse]\nOne two three\nLeaves for me"
    s, e = series_from_dict(SERIES), episode_from_dict(d)
    calls = []

    def fake_sing(scene_id, lyrics, lang):
        calls.append((scene_id, lang))
        sr = 48000
        t = np.arange(int(sr * 3.0)) / sr
        return (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32), sr, {
            "model": "test", "qc": {"lyric_recall": 1.0}, "files": {"wav": "x.wav"}, "generation_seconds": 0}

    mp4, tl = animatic.render(s, e, Studio(settings), tmp_path / "o", sing=fake_sing)
    assert calls == [(e.scenes[0].id, e.language)]
    assert tl.song_placeholders == [] and tl.songs[0]["scene"] == e.scenes[0].id
    sung = [c for c in tl.cues if c.text.startswith("♪")]
    assert [c.text for c in sung] == ["♪ One two three", "♪ Leaves for me"]
    assert sung[0].end <= sung[1].start + 1e-6
    assert "♪ One two three" in (tmp_path / "o" / "subtitles.srt").read_text()
