"""AINA Avatar Studio: talking avatars with real lip-sync.

lipsync(video_or_photo, audio)  -> MuseTalk 1.5 re-draws the mouth for every frame from the audio.
talking(photo, audio, motion=True) -> Video Studio (Wan I2V) first animates the photo (head motion, blinks,
                                      expressions), then MuseTalk syncs the mouth to the voice.
Consent: only the owner's own face/voice, or people who gave explicit permission, or invented characters.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

from aina_voice.config import load_settings

WORKER = Path(__file__).with_name("worker.py")


class AvatarUnavailable(RuntimeError):
    pass


def paths() -> dict[str, Path]:
    home = Path(os.environ.get("AINA_AVATAR_HOME", Path.home() / ".aina-studio" / "engines" / "musetalk"))
    return {"python": Path(os.environ.get("AINA_AVATAR_PYTHON", os.environ.get("AINA_ML_PYTHON", sys.executable))),
            "root": Path(os.environ.get("AINA_MUSETALK_ROOT", home / "MuseTalk")),
            "models": Path(os.environ.get("AINA_MUSETALK_MODELS", home / "models"))}


def check() -> tuple[bool, str]:
    p = paths()
    need = [p["root"] / "musetalk" / "models" / "unet.py", p["models"] / "musetalkV15" / "unet.pth",
            p["models"] / "sd-vae" / "config.json", p["models"] / "whisper" / "config.json",
            p["models"] / "face_landmarker.task"]
    missing = [str(x) for x in need if not x.exists()]
    if missing:
        return False, "MuseTalk not installed (avatar_studio/scripts/install_musetalk.sh): missing " + ", ".join(missing)
    return True, "MuseTalk 1.5 (MIT) + MediaPipe (Apache-2.0)"


def _private(d: Path) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    return d


class AvatarStudio:
    def __init__(self, video=None):
        self.root = _private(load_settings().data_dir / "avatars")
        self._video = video

    def _new(self, kind: str) -> Path:
        return _private(self.root / f"{time.strftime('%Y%m%d-%H%M%S')}-{kind}-{uuid.uuid4().hex[:6]}")

    def lipsync(self, source: str, audio: str, fps: int = 25, name: str = "lipsync", batch: int = 8) -> dict:
        ok, msg = check()
        if not ok:
            raise AvatarUnavailable(msg)
        p = paths()
        out = self._new(name)
        env = dict(os.environ, AINA_MUSETALK_ROOT=str(p["root"]), AINA_MUSETALK_MODELS=str(p["models"]))
        job = {"video": str(source), "audio": str(audio), "out": str(out / f"{name}.mp4"), "fps": fps, "batch": batch}
        r = subprocess.run([str(p["python"]), str(WORKER), json.dumps(job)], env=env, capture_output=True, text=True)
        lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
        res = json.loads(lines[-1]) if lines else {"ok": False, "error": r.stderr[-2000:]}
        if not res.get("ok"):
            raise RuntimeError(f"lip-sync failed: {res.get('error')}")
        res.update(source=str(source), audio=str(audio))
        (out / "meta.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return res

    def talking(self, photo: str, audio: str, motion: bool = True, motion_seconds: float = 3.0,
                prompt: str = "", size: str = "1:1_draft", seed: int = 0) -> dict:
        """Photo -> (optional) natural head motion with Wan I2V -> lip-sync. Motion clip is looped back and forth."""
        meta = {"photo": str(photo)}
        source = photo
        if motion:
            video = self._video
            if video is None:
                from aina_video.studio import VideoStudio
                video = VideoStudio()
            m = video.generate(prompt or ("the person looks at the camera and talks calmly and warmly, natural "
                                          "subtle head movement, natural blinking, soft facial expressions, mouth "
                                          "closed, static camera, photorealistic"),
                               image=str(photo), size=size, seconds=motion_seconds, seed=seed, name="avatar-motion")
            source = m["file"]
            meta["motion"] = {"file": m["file"], "generation_seconds": m.get("generation_seconds"),
                              "model": m.get("model")}
        res = self.lipsync(source, audio, name="talking")
        res.update(meta)
        Path(res["file"]).with_name("meta.json").write_text(json.dumps(res, ensure_ascii=False, indent=2),
                                                            encoding="utf-8")
        return res
