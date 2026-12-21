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


@needs_espeak
def test_generated_shots_become_scene_video(tmp_path, settings):
    from aina_kids import animatic
    s, e = series_from_dict(SERIES), episode_from_dict(make_episode())
    vis = tmp_path / "vis"
    vis.mkdir()
    sid = e.scenes[0].id
    for k, col in ((1, "red"), (2, "blue")):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=832x480:d=1.5:r=24",
                        "-vf", f"drawbox=c={col}:t=20", "-pix_fmt", "yuv420p", str(vis / f"{sid}_{k}.mp4")], check=True)
    mp4, tl = animatic.render(s, e, Studio(settings), tmp_path / "o", visuals_dir=vis)
    assert mp4.name == "episode.mp4" and tl.animated_scenes == [sid]
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json",
                                       str(mp4)], capture_output=True, text=True).stdout)
    assert abs(float(probe["format"]["duration"]) - tl.duration_s) < 0.6
    v = next(st for st in probe["streams"] if st["codec_type"] == "video")
    assert (v["width"], v["height"]) == (1080, 1920)


def test_shot_prompts_cover_every_shot(series, episode):
    from aina_kids.visuals import shot_prompts
    shots = shot_prompts(series, episode)
    assert len(shots) == sum(max(1, sc.shots) for sc in episode.scenes)
    assert all(series.style.render in s["prompt"] for s in shots)


def test_song_cache_reused_without_music_model(tmp_path, monkeypatch):
    import json as _json
    import numpy as _np
    from aina_kids import songs
    from aina_voice import audio as _audio
    cache = tmp_path / "songs"
    cache.mkdir()
    _audio.write(cache / "s5_ru.wav", _np.zeros(2400, dtype=_np.float32), 24000)
    (cache / "s5_ru.json").write_text(_json.dumps({"qc": {"recall": 0.9}}), encoding="utf-8")
    monkeypatch.setitem(__import__("sys").modules, "aina_music", None)  # music model not installed
    series = type("S", (), {"id": "x", "age_band": "3-5"})()
    sing = songs.make_singer(series, cache_dir=cache)
    wav, sr, meta = sing("s5", "la la", "ru")
    assert sr == 24000 and meta["qc"]["recall"] == 0.9
    assert songs.make_singer(series, cache_dir=tmp_path / "empty") is None


def test_fit_speed_cycles_shots_instead_of_freezing():
    from aina_kids.animatic import _fit_speed
    assert _fit_speed(9.0, 10.0) == (0.9, False)
    assert _fit_speed(6.0, 10.0) == (0.6, False)
    assert _fit_speed(12.0, 10.0) == (1.0, False)
    assert _fit_speed(9.0, 62.0) == (0.8, True)  # long song scene: loop, never a held still
