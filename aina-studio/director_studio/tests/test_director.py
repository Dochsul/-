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
