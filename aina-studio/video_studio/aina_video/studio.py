"""AINA Video Studio: text->video and image->video with FastWan2.2-TI2V-5B / Wan2.2-TI2V-5B (Apache-2.0),
plus FFmpeg tools for what a video editor needs around the model: scene merge, aspect conversion,
upscaling to Full HD / 4K, extending a scene by chaining (last frame -> next clip's first frame).

Honesty rules (see SKILL.md): a clip produced here is real neural video generation; nothing in this module
fakes motion with slideshows or moving shapes. When the model is not installed it fails loudly.

Env: AINA_ML_PYTHON (python with diffusers >= 0.39), AINA_WAN_DIR, AINA_WAN_TEXT_DIR (optional).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from aina_voice.config import _private_dir, load_settings

WORKER = Path(__file__).with_name("worker.py")
MODEL = "FastWan2.2-TI2V-5B (Apache-2.0), 3-step DMD distillation of Wan2.2-TI2V-5B"

# width x height must be multiples of 32; frames = 4k + 1. 24 fps.
SIZES = {
    "16:9": (1280, 704), "9:16": (704, 1280),
    "16:9_draft": (832, 480), "9:16_draft": (480, 832), "1:1_draft": (640, 640),
    "16:9_preview": (512, 288), "9:16_preview": (288, 512),
}


class VideoUnavailable(RuntimeError):
    pass


def paths() -> dict:
    home = Path(os.environ.get("AINA_VIDEO_HOME", Path.home() / ".aina-studio" / "engines" / "wan"))
    wan = Path(os.environ.get("AINA_WAN_DIR", home / "FastWan2.2-TI2V-5B"))
    return {"python": Path(os.environ.get("AINA_ML_PYTHON", sys.executable)), "wan": wan,
            "text": Path(os.environ.get("AINA_WAN_TEXT_DIR", wan))}


def check() -> tuple[bool, str]:
    p = paths()
    if not (p["wan"] / "transformer").exists():
        return False, f"Wan weights not found at {p['wan']}: run video_studio/scripts/install_wan.sh"
    if not (p["text"] / "text_encoder").exists():
        return False, f"Wan text encoder not found at {p['text']}"
    return True, MODEL


def frames_for(seconds: float, fps: int = 24) -> int:
    n = max(1, round(seconds * fps / 4))
    return 4 * n + 1


class _Worker:
    def __init__(self):
        p = paths()
        if not (p["wan"] / "transformer").exists() and not (p["text"] / "text_encoder").exists():
            raise VideoUnavailable(check()[1])
        env = dict(os.environ, AINA_WAN_DIR=str(p["wan"]), AINA_WAN_TEXT_DIR=str(p["text"]))
        log = _private_dir(load_settings().data_dir / "logs") / "video-worker.log"
        self.proc = subprocess.Popen([str(p["python"]), str(WORKER)], env=env, text=True, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=open(log, "a"))
        self.log = log
        self.info = self._read()
        self.lock = threading.Lock()

    def _read(self) -> dict:
        line = self.proc.stdout.readline()
        if not line:
            raise VideoUnavailable(f"video worker exited (out of memory?) - see {self.log}")
        return json.loads(line)

    def run(self, job: dict) -> dict:
        with self.lock:
            self.proc.stdin.write(json.dumps(job) + "\n")
            self.proc.stdin.flush()
            return self._read()


class VideoStudio:
    def __init__(self):
        self.root = _private_dir(load_settings().data_dir / "video")
        self._worker: _Worker | None = None

    @property
    def worker(self) -> _Worker:
        if self._worker is None or self._worker.proc.poll() is not None:
            self._worker = _Worker()
        return self._worker

    def _new(self, kind: str) -> Path:
        return _private_dir(self.root / f"{time.strftime('%Y%m%d-%H%M%S')}-{kind}-{uuid.uuid4().hex[:6]}")

    def encode(self, prompts: list[str], out: str | Path) -> Path:
        """Encode prompts once (text encoder only); reuse the file for many clips."""
        r = self.worker.run({"op": "encode", "prompts": prompts, "out": str(out)})
        if not r.get("ok"):
            raise RuntimeError(f"prompt encoding failed: {r.get('error')}")
        return Path(out)

    def generate(self, prompt: str = "", image: str | None = None, size: str = "16:9_draft", seconds: float = 2.0,
                 seed: int = 0, fps: int = 24, embeds: str | None = None, index: int = 0, name: str = "clip") -> dict:
        """Text->video (image=None) or image->video (image = first frame, e.g. an Image Studio character)."""
        w, h = SIZES[size]
        out = self._new(name)
        job = {"op": "generate", "width": w, "height": h, "frames": frames_for(seconds, fps), "seed": seed,
               "fps": fps, "out": str(out / f"{name}.mp4")}
        if embeds:
            job.update(embeds=str(embeds), index=index)
        else:
            job["prompt"] = prompt
        if image:
            job["image"] = str(image)
        r = self.worker.run(job)
        if not r.get("ok"):
            raise RuntimeError(f"video generation failed: {r.get('error')}")
        meta = {"model": MODEL, "mode": "image-to-video" if image else "text-to-video", "prompt": prompt,
                "image": image, "size": [w, h], "frames": r["frames"], "fps": fps, "seed": seed,
                "device": self.worker.info.get("device"), "generation_seconds": r["seconds"],
                "peak_rss_gb": r.get("peak_rss_gb"), "file": r["out"]}
        (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return meta

    def extend(self, clip: str, prompt: str = "", embeds: str | None = None, index: int = 0, **kw) -> dict:
        """Continue a scene: the last frame of `clip` becomes the first frame of the next clip."""
        last = Path(clip).with_suffix(".last.png")
        last_frame(clip, last)
        return self.generate(prompt, image=str(last), embeds=embeds, index=index, name="extend", **kw)


def last_frame(video: str | Path, dst: str | Path) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-sseof", "-0.1", "-i", str(video), "-update", "1",
                    "-frames:v", "1", str(dst)], check=True)
    return Path(dst)


def concat(clips: list[str | Path], out: str | Path, xfade: float = 0.0, fps: int = 24) -> Path:
    """Merge scenes. xfade > 0 makes a cross-dissolve of that many seconds between clips."""
    clips = [str(c) for c in clips]
    if xfade <= 0 or len(clips) == 1:
        lst = Path(out).with_suffix(".txt")
        lst.write_text("".join(f"file '{Path(c).resolve()}'\n" for c in clips))
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps), "-an", str(out)], check=True)
        lst.unlink()
        return Path(out)
    durs = [float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", c],
                                 capture_output=True, text=True, check=True).stdout) for c in clips]
    inputs = sum((["-i", c] for c in clips), [])
    fc, prev, off = [], "[0:v]", 0.0
    for i in range(1, len(clips)):
        off += durs[i - 1] - xfade
        lab = f"[v{i}]"
        fc.append(f"{prev}[{i}:v]xfade=transition=fade:duration={xfade}:offset={off:.3f}{lab}")
        prev = lab
    subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(fc), "-map", prev,
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps), str(out)], check=True)
    return Path(out)


def resize(video: str | Path, out: str | Path, target: str = "1080p", vertical: bool | None = None) -> Path:
    """Upscale/convert: 1080p (1920x1080 or 1080x1920) or 4k (3840x2160). Lanczos + light sharpening:
    this adds pixels, not new detail - say so when delivering."""
    w, h = {"1080p": (1920, 1080), "4k": (3840, 2160), "720p": (1280, 720)}[target]
    if vertical is None:
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=width,height", "-of", "csv=p=0", str(video)], capture_output=True, text=True,
                               check=True).stdout.strip().split(",")
        vertical = int(probe[1]) > int(probe[0])
    if vertical:
        w, h = h, w
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,"
          f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,unsharp=5:5:0.6")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf", vf, "-c:v", "libx264", "-crf", "17",
                    "-preset", "slow", "-pix_fmt", "yuv420p", "-c:a", "copy", str(out)], check=True)
    return Path(out)


def reframe(video: str | Path, out: str | Path, aspect: str = "9:16") -> Path:
    """Horizontal <-> vertical by centre crop (no letterbox)."""
    num, den = (int(x) for x in aspect.split(":"))
    vf = f"crop='min(iw,ih*{num}/{den})':'min(ih,iw*{den}/{num})'"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf", vf, "-c:v", "libx264", "-crf", "18",
                    "-pix_fmt", "yuv420p", "-c:a", "copy", str(out)], check=True)
    return Path(out)
