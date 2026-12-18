"""eSpeak NG — robotic system voice, NO cloning.

Used only to test the pipeline end-to-end on machines without a GPU or without
downloaded model weights, and for quick drafts. It is clearly labelled in the UI
so nobody mistakes it for the cloned voice.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from .. import audio
from .base import EngineInfo, EngineUnavailable, SynthParams, TTSEngine

VOICES = {"ru": "ru", "fr": "fr-fr", "en": "en-us"}


class EspeakEngine(TTSEngine):
    info = EngineInfo(
        id="espeak",
        name="eSpeak NG (system voice, no cloning - test/draft only)",
        code_license="GPL-3.0",
        weights_license="n/a (rule-based)",
        commercial_use="Audio output: yes",
        voice_cloning=False,
        languages=["ru", "fr", "en"],
        min_hardware="any CPU",
        notes="Robotic quality. For pipeline tests and drafts only.",
    )

    @classmethod
    def check(cls) -> tuple[bool, str]:
        if shutil.which("espeak-ng"):
            return True, "installed"
        return False, "not installed (apt install espeak-ng / brew install espeak-ng)"

    def synthesize(self, text, params: SynthParams, reference=None, ref_text=None, cache_path=None):
        if not self.check()[0]:
            raise EngineUnavailable("espeak-ng is not installed")
        voice = VOICES.get(params.language)
        if voice is None:
            raise EngineUnavailable(f"eSpeak voice for '{params.language}' not configured")
        variant = params.extra.get("espeak_variant")  # e.g. "f3", "m2", "klatt" for distinct dialogue voices
        if variant:
            voice = f"{voice}+{variant}"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.wav"
            proc = subprocess.run(["espeak-ng", "-v", voice, "-s", "155", "-w", str(out), "--", text],
                                  capture_output=True, text=True)
            if proc.returncode != 0:
                raise EngineUnavailable(f"espeak-ng failed: {proc.stderr.strip()}")
            return audio.read(out)
