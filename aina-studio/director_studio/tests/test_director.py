"""Pipeline logic with fake studios (real ffmpeg for the edit). These tests do NOT prove generation quality."""
import subprocess

import numpy as np
import pytest

from aina_director.director import Director, Plan, draft_plan

pytest.importorskip("aina_cine")
pytest.importorskip("aina_voice")


class FakeVoice:
    def render_audio(self, text, spec, params):
        sr = 24000
        return (0.2 * np.sin(np.linspace(0, 440 * 2 * np.pi, sr))).astype(np.float32), sr, "fake"


class FakeImage:
    def generate(self, prompt, style, size, seed, name):
        p = FakeImage.dir / f"{name}.png"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=teal:s=320x180", "-frames:v", "1",
                        str(p)], check=True)
        return {"paths": [str(p)]}


class FakeVideo:
    def generate(self, prompt, image, size, seconds, seed, name):
        p = FakeImage.dir / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=320x180:d={seconds}:r=24",
                        "-pix_fmt", "yuv420p", str(p)], check=True)
        return {"file": str(p)}


class FakeMusic:
    def generate(self, req, title):
        p = FakeImage.dir / "m.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=f=220:d={req.duration}",
                        str(p)], check=True)
        return {"files": {"wav": str(p)}}


def test_draft_plan_splits_brief():
    p = draft_plan("Первая сцена. Вторая сцена! Третья? Четвёртая.", max_scenes=2)
    assert [s.id for s in p.scenes] == ["s1", "s2"] and "Вторая" in p.scenes[0].narration
    with pytest.raises(ValueError):
        draft_plan("x", aspect="4:3")


def test_manual_mode_stops_and_auto_finishes(tmp_path):
    FakeImage.dir = tmp_path
    folder = tmp_path / "proj"
    draft_plan("Утро в горах. Солнце встаёт над озером.", title="Утро", max_scenes=2).save(folder)
    d = Director(folder, {"voice": FakeVoice(), "image": FakeImage(), "video": FakeVideo(), "music": FakeMusic()})
    r = d.run(mode="manual")
    assert r["ran"] == ["voice"] and not r["status"]["keyframes"]
    pytest.importorskip("aina_music")
    r = d.run(mode="auto")
    assert r["ran"] == ["keyframes", "clips", "music", "edit", "qc"] and r["final"]
    plan = Plan.load(folder)
    assert plan.log["qc"]["ok"] is not None and (folder / "cover.png").exists()
    assert d.run()["ran"] == []  # resumable: nothing left to do


def test_real_voice_studio_is_constructed(tmp_path, monkeypatch):
    monkeypatch.setenv("AINA_DATA_DIR", str(tmp_path / "data"))
    from aina_director.director import Director
    from aina_voice.pipeline import Studio
    assert isinstance(Director(tmp_path)._studio("voice"), Studio)


def test_clip_prompts_encoded_once_and_reused(tmp_path):
    FakeImage.dir = tmp_path
    calls = {"encode": 0, "embeds": []}

    class EncodingVideo(FakeVideo):
        def encode(self, prompts, out):
            calls["encode"] += 1
            out.write_bytes(b"embeds")

        def generate(self, prompt, image, size, seconds, seed, name, embeds=None, index=0):
            calls["embeds"].append((embeds, index))
            return super().generate(prompt, image, size, seconds, seed, name)

    folder = tmp_path / "proj"
    draft_plan("Утро в горах. Солнце встаёт.", max_scenes=2).save(folder)
    d = Director(folder, {"voice": FakeVoice(), "image": FakeImage(), "video": EncodingVideo()})
    d.run(until="clips")
    assert calls["encode"] == 1 and [i for _, i in calls["embeds"]] == [0, 1]
    assert all(e and e.endswith("prompts.pt") for e, _ in calls["embeds"])


def test_fit_speed_loops_short_clips_instead_of_freezing():
    from aina_director.director import fit_speed
    assert fit_speed(2.0, 2.5) == (0.8, False)
    assert fit_speed(2.0, 9.0) == (0.8, True)
    assert fit_speed(0, 4.0) == (1.0, False)


def test_voice_and_keyframes_resume_scene_by_scene(tmp_path):
    FakeImage.dir = tmp_path
    calls = {"voice": 0, "image": []}

    class CountingVoice(FakeVoice):
        def render_audio(self, text, spec, params):
            calls["voice"] += 1
            return super().render_audio(text, spec, params)

    class SizedImage(FakeImage):
        def generate(self, prompt, style, size, seed, name):
            calls["image"].append(size)
            return super().generate(prompt, style, size, seed, name)

    folder = tmp_path / "proj"
    plan = draft_plan("Первая. Вторая. Третья.", title="T", max_scenes=3)
    plan.key_size = "draft_16:9"
    plan.save(folder)
    (folder / "voice").mkdir()
    d = Director(folder, {"voice": CountingVoice(), "image": SizedImage()})
    sr = 24000
    from aina_voice import audio
    audio.write(folder / "voice" / "s1.wav", np.zeros(2 * sr, dtype=np.float32), sr)   # left by an interrupted run
    (folder / "keys").mkdir()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=64x36", "-frames:v", "1",
                    str(folder / "keys" / "s2.png")], check=True)
    d.run(until="keyframes")
    assert calls["voice"] == 2 and calls["image"] == ["draft_16:9", "draft_16:9"]
    assert Plan.load(folder).scenes[0].voice_s == 2.0


def test_join_chapters_copies_streams(tmp_path):
    from aina_director.director import join_chapters
    for i in (1, 2):
        (tmp_path / f"ch{i}").mkdir()
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:d=1:r=24", "-f", "lavfi",
                        "-i", "sine=d=1", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                        str(tmp_path / f"ch{i}" / "final.mp4")], check=True)
    out = join_chapters([tmp_path / "ch1", tmp_path / "ch2"], tmp_path / "film.mp4")
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(out)], capture_output=True, text=True).stdout)
    assert 1.9 < dur < 2.2
    with pytest.raises(FileNotFoundError):
        join_chapters([tmp_path / "nope"], tmp_path / "x.mp4")


def test_export_short_is_vertical_with_cta(tmp_path):
    pytest.importorskip("aina_music")
    FakeImage.dir = tmp_path
    folder = tmp_path / "proj"
    draft_plan("Утро в горах. Солнце встаёт.", title="Утро", max_scenes=2).save(folder)
    d = Director(folder, {"voice": FakeVoice(), "image": FakeImage(), "video": FakeVideo(), "music": FakeMusic()})
    d.run("auto")
    from aina_voice import audio
    cta = tmp_path / "cta.wav"
    audio.write(cta, np.zeros(24000 * 2, dtype=np.float32), 24000)
    out = d.export_short(tmp_path / "short.mp4", "Подписывайтесь и ставьте лайк", cta)
    wh = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height",
                         "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.strip()
    assert wh == "1080,1920"
    full = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 str(folder / "final.mp4")], capture_output=True, text=True).stdout)
    short = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                  str(out)], capture_output=True, text=True).stdout)
    assert short > full + 2.5          # the call to action is added at the end
    assert "Подписывайтесь" in (folder / "edit" / "subs_short.ass").read_text(encoding="utf-8")


def test_mixed_mode_uses_camera_moves_for_still_scenes(tmp_path):
    FakeImage.dir = tmp_path
    calls = {"video": 0, "sizes": []}

    class CountingVideo(FakeVideo):
        def generate(self, *a, **k):
            calls["video"] += 1
            return super().generate(*a, **k)

    class SizedImage(FakeImage):
        def generate(self, prompt, style, size, seed, name):
            calls["sizes"].append(size)
            return super().generate(prompt, style, size, seed, name)

    folder = tmp_path / "proj"
    plan = draft_plan("Первая. Вторая. Третья.", title="T", max_scenes=3)
    plan.key_size, plan.still_key_size = "draft_16:9", "mid_16:9"
    plan.scenes[1].clip_seconds = plan.scenes[2].clip_seconds = 0
    plan.save(folder)
    d = Director(folder, {"voice": FakeVoice(), "image": SizedImage(), "video": CountingVideo()})
    d.run(until="clips")
    assert calls["video"] == 1 and calls["sizes"] == ["draft_16:9", "mid_16:9", "mid_16:9"]
    p = Plan.load(folder)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(folder / "clips" / "s2.mp4")], capture_output=True, text=True).stdout)
    assert abs(dur - (p.scenes[1].seconds + 1.0)) < 0.1


def test_run_until_never_goes_past_a_finished_stage(tmp_path):
    FakeImage.dir = tmp_path
    calls = {"image": 0}

    class CountingImage(FakeImage):
        def generate(self, *a, **k):
            calls["image"] += 1
            return super().generate(*a, **k)

    folder = tmp_path / "proj"
    draft_plan("Первая. Вторая.", title="T", max_scenes=2).save(folder)
    d = Director(folder, {"voice": FakeVoice(), "image": CountingImage()})
    d.run(until="voice")
    r = d.run(until="voice")              # voice is already done: must stop, not start keyframes
    assert r["ran"] == [] and calls["image"] == 0
