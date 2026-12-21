import subprocess

import pytest

from aina_video import studio


def _clip(path, color, seconds=1, size="320x176"):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color={color}:s={size}:d={seconds}:r=24",
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def _probe(path, entry):
    return subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", entry,
                           "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout.strip()


def test_frames_are_4k_plus_1():
    for s in (0.5, 1, 2, 5):
        n = studio.frames_for(s)
        assert n % 4 == 1 and abs(n / 24 - s) < 0.2


def test_sizes_are_multiples_of_32():
    for w, h in studio.SIZES.values():
        assert w % 32 == 0 and h % 32 == 0


def test_check_reports_missing_weights(tmp_path, monkeypatch):
    monkeypatch.setenv("AINA_WAN_DIR", str(tmp_path / "none"))
    ok, msg = studio.check()
    assert not ok and "install_wan.sh" in msg


def test_concat_xfade_resize_reframe_lastframe(tmp_path):
    a, b = _clip(tmp_path / "a.mp4", "red"), _clip(tmp_path / "b.mp4", "blue")
    out = studio.concat([a, b], tmp_path / "ab.mp4", xfade=0.25)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(out)], capture_output=True, text=True).stdout)
    assert 1.6 < dur < 1.9
    hd = studio.resize(out, tmp_path / "hd.mp4", "1080p")
    assert _probe(hd, "stream=width,height") == "1920,1080"
    v = studio.reframe(hd, tmp_path / "v.mp4", "9:16")
    w, h = map(int, _probe(v, "stream=width,height").split(","))
    assert abs(w / h - 9 / 16) < 0.01
    png = studio.last_frame(b, tmp_path / "last.png")
    assert png.stat().st_size > 0


def test_dmd_schedule_matches_fastvideo():
    torch = pytest.importorskip("torch")
    pytest.importorskip("diffusers")
    from aina_video.worker import dmd_scheduler_cls
    s = dmd_scheduler_cls()(num_train_timesteps=1000, shift=5.0)
    s.set_timesteps(3)
    sig = [round(x, 3) for x in s.sigmas.tolist()]
    assert sig[0] == 1.0 and 0.93 < sig[1] < 0.95 and 0.84 < sig[2] < 0.85 and sig[3] == 0.0
    x, v = torch.ones(1, 2), torch.full((1, 2), 0.5)
    for _ in range(3):
        x = s.step(v, None, x)[0]
    assert x.shape == (1, 2)
