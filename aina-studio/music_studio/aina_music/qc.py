"""Quality control for sung vocals: transcribe the track with Whisper (faster-whisper, MIT) and measure
how many lyric words are actually sung. Used to pick the best take and to reject "mumbled" vocals.

Whisper runs in whichever Python has faster-whisper installed: AINA_ASR_PYTHON (default: this one).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

_TAG = re.compile(r"\[[^\]]*\]")
_WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", re.UNICODE)

_SCRIPT = r"""
import json, subprocess, sys
import numpy as np
from faster_whisper import WhisperModel
path, lang, size = sys.argv[1], sys.argv[2], sys.argv[3]
raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                     capture_output=True, check=True).stdout
m = WhisperModel(size, device="cpu", compute_type="int8")
segs, _ = m.transcribe(np.frombuffer(raw, np.float32), language=lang or None, condition_on_previous_text=False)
print(json.dumps({"text": " ".join(s.text.strip() for s in segs)}, ensure_ascii=False))
"""


def words(text: str) -> list[str]:
    text = _TAG.sub(" ", text).lower().replace("ё", "е")
    return _WORD.findall(text)


def lyric_recall(lyrics: str, transcript: str) -> float:
    """Share of lyric words (with multiplicity) found in the transcript, 0..1."""
    want, got = Counter(words(lyrics)), Counter(words(transcript))
    total = sum(want.values())
    if not total:
        return 1.0
    return round(sum(min(n, got[w]) for w, n in want.items()) / total, 3)


def available() -> bool:
    py = os.environ.get("AINA_ASR_PYTHON", sys.executable)
    r = subprocess.run([py, "-c", "import faster_whisper"], capture_output=True)
    return r.returncode == 0


def transcribe(path: str | Path, language: str = "", model: str = "small") -> str:
    py = os.environ.get("AINA_ASR_PYTHON", sys.executable)
    r = subprocess.run([py, "-c", _SCRIPT, str(path), language, model], capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        raise RuntimeError(f"Whisper failed: {r.stderr[-400:]}")
    return json.loads(r.stdout.strip().splitlines()[-1])["text"]


def check_vocals(path: str | Path, lyrics: str, language: str, model: str = "small") -> dict:
    text = transcribe(path, language, model)
    return {"asr_model": f"faster-whisper {model}", "transcript": text, "lyric_recall": lyric_recall(lyrics, text)}
