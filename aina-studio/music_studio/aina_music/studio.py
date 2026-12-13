"""Music Studio: request -> ACE-Step worker -> loudness-normalised WAV + MP3 in the private data dir.

ACE-Step 1.5 needs Python 3.11/3.12 and its own torch, so it runs in a separate virtualenv
(scripts/install_ace.sh) as a long-lived worker process. Configure with:
  AINA_ACE_PYTHON       python of that venv
  AINA_ACE_ROOT         ACE-Step-1.5 source checkout
  AINA_ACE_CHECKPOINTS  weights folder (ACE-Music/Ace-Step1.5)
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import uuid
from dataclasses import asdict
from pathlib import Path

from aina_voice import audio
from aina_voice.config import _private_dir, load_settings

from . import qc
from .presets import MusicRequest, build

WORKER = Path(__file__).with_name("ace_worker.py")
DEFAULT_HOME = Path.home() / ".aina-studio" / "engines" / "ace-step"


class MusicUnavailable(RuntimeError):
    pass


def ace_paths() -> dict[str, Path]:
    home = Path(os.environ.get("AINA_ACE_HOME", DEFAULT_HOME))
    return {
        "python": Path(os.environ.get("AINA_ACE_PYTHON", home / "venv" / "bin" / "python")),
        "root": Path(os.environ.get("AINA_ACE_ROOT", home / "ACE-Step-1.5")),
        "checkpoints": Path(os.environ.get("AINA_ACE_CHECKPOINTS", home / "checkpoints")),
    }


def check() -> tuple[bool, str]:
    p = ace_paths()
    for name, path in p.items():
        if not path.exists():
            return False, f"ACE-Step {name} not found at {path}: run music_studio/scripts/install_ace.sh"
    if not (p["checkpoints"] / "acestep-v15-turbo" / "model.safetensors").exists():
        return False, "ACE-Step weights missing: run install_ace.sh"
    return True, "ACE-Step 1.5 (MIT) ready"


class _Worker:
    def __init__(self):
        ok, msg = check()
        if not ok:
            raise MusicUnavailable(msg)
        p = ace_paths()
        env = dict(os.environ, ACESTEP_CHECKPOINTS_DIR=str(p["checkpoints"]), ACESTEP_PROJECT_ROOT=str(p["root"]),
                   PYTHONPATH=str(p["root"]))
        log = _private_dir(load_settings().data_dir / "logs") / "music-worker.log"
        self.proc = subprocess.Popen([str(p["python"]), str(WORKER)], cwd=str(p["root"]), env=env, text=True,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(log, "a"))
        self.info = self._read()
        if not self.info.get("ready"):
            raise MusicUnavailable(self.info.get("error", f"worker failed, see {log}"))
        self.lock = threading.Lock()

    def _read(self) -> dict:
        line = self.proc.stdout.readline()
        if not line:
            raise MusicUnavailable("music worker exited (out of memory?) - see ~/.aina-studio/logs/music-worker.log")
        return json.loads(line)

    def run(self, job: dict) -> dict:
        with self.lock:
            self.proc.stdin.write(json.dumps(job) + "\n")
            self.proc.stdin.flush()
            return self._read()


class MusicStudio:
    def __init__(self, settings=None):
        self.settings = settings or load_settings()
        self.out_root = _private_dir(self.settings.data_dir / "music")
        self._worker: _Worker | None = None

    @property
    def worker(self) -> _Worker:
        if self._worker is None or self._worker.proc.poll() is not None:
            self._worker = _Worker()
        return self._worker

    def generate(self, req: MusicRequest, title: str = "", takes: int = 1, min_recall: float = 0.7) -> dict:
        """Generate a track. With vocals and takes > 1, every take is transcribed with Whisper (qc.py) and
        generation stops at the first take whose lyric recall >= min_recall; the best take is kept."""
        spec = build(req)
        gid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        out = _private_dir(self.out_root / gid)
        do_qc = not spec["instrumental"] and (takes > 1 or os.environ.get("AINA_MUSIC_QC") == "1") and qc.available()
        tries, best = [], None
        for i in range(max(1, takes)):
            seed = spec["seed"] + i * 7919
            res = self.worker.run({**spec, "seed": seed, "out_dir": str(out / f"raw{i}")})
            if not res.get("ok"):
                tries.append({"seed": seed, "error": res.get("error")})
                continue
            t = {"seed": seed, "path": res["path"], "seconds": res["seconds"], "peak_rss_gb": res.get("peak_rss_gb")}
            if do_qc:
                t.update(qc.check_vocals(res["path"], spec["lyrics"], spec["language"]))
            tries.append(t)
            if best is None or t.get("lyric_recall", 0) > best.get("lyric_recall", 0):
                best = t
            if not do_qc or t["lyric_recall"] >= min_recall:
                break
        if best is None:
            raise RuntimeError(f"Music generation failed: {tries[-1].get('error')}")
        files = audio.export(best["path"], out / "track", formats=("wav", "mp3"), normalize=True)
        meta = {"id": gid, "title": title, "request": asdict(req), "model_input": {**spec, "seed": best["seed"]},
                "model": "ACE-Step 1.5 turbo (MIT)", "device": self.worker.info.get("device"),
                "lm_thinking": self.worker.info.get("lm"), "generation_seconds": round(sum(
                    t.get("seconds", 0) for t in tries), 1),
                "peak_rss_gb": best.get("peak_rss_gb"), "duration_s": round(audio.duration(files["wav"]), 2),
                "takes": [{k: v for k, v in t.items() if k != "path"} for t in tries],
                "qc": {k: best[k] for k in ("asr_model", "lyric_recall", "transcript") if k in best} or None,
                "files": {k: str(v) for k, v in files.items()}}
        (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return meta


def mux_with_video(video: str | Path, music: str | Path, out: str | Path, music_db: float = -14.0,
                   duck_under_voice: bool = True) -> Path:
    """Lay music under a video's own audio (voice), ducking it while someone speaks."""
    video, music, out = str(video), str(music), str(out)
    dur = audio.duration(video)
    if duck_under_voice:
        fc = (f"[1:a]aloop=-1:size=2e9,atrim=0:{dur:.3f},volume={music_db}dB[m];"
              "[0:a]asplit[v][sc];[m][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[d];"
              "[v][d]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-16:TP=-1.5[a]")
    else:
        fc = f"[1:a]atrim=0:{dur:.3f},loudnorm=I=-16:TP=-1.5[a]"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", video, "-i", music, "-filter_complex", fc,
                    "-map", "0:v", "-map", "[a]", "-map", "0:s?", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-c:s", "copy", "-movflags", "+faststart", out], check=True)
    return Path(out)
