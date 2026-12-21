"""Chatterbox Multilingual (Resemble AI) — zero-shot voice cloning, 23 languages incl. ru/fr/en.

Code + weights: MIT. Output carries Resemble's inaudible "Perth" watermark
(responsible-AI marker; it does not affect listening quality).
Install: pip install chatterbox-tts   (weights ~2 GB download from huggingface.co on first run,
or set AINA_CHATTERBOX_DIR to a local folder with the checkpoint files).
"""

from __future__ import annotations

import importlib.util
import os
import threading
from pathlib import Path

import numpy as np

from .base import EngineInfo, EngineUnavailable, SynthParams, TTSEngine, pick_device


class ChatterboxEngine(TTSEngine):
    info = EngineInfo(
        id="chatterbox",
        name="Chatterbox Multilingual (Resemble AI)",
        code_license="MIT",
        weights_license="MIT",
        commercial_use="Yes",
        voice_cloning=True,
        languages=["ru", "fr", "en", "+20 more"],
        min_hardware="NVIDIA GPU 6-8 GB VRAM recommended; Apple Silicon (MPS) works; CPU works but slowly",
        notes="Emotion/expressiveness control (exaggeration). Reference audio 10-30 s. Adds an inaudible watermark.",
    )

    _model = None
    _lock = threading.Lock()

    @classmethod
    def check(cls) -> tuple[bool, str]:
        if importlib.util.find_spec("chatterbox") is None:
            return False, "not installed (pip install chatterbox-tts)"
        local = os.environ.get("AINA_CHATTERBOX_DIR")
        if local:
            return Path(local).is_dir(), f"local weights: {local}"
        return True, "installed; weights download from huggingface.co on first use"

    def _load(self):
        with self._lock:
            if ChatterboxEngine._model is None:
                ok, status = self.check()
                if not ok:
                    raise EngineUnavailable(f"Chatterbox unavailable: {status}")
                from chatterbox.mtl_tts import ChatterboxMultilingualTTS
                device = pick_device()
                local = os.environ.get("AINA_CHATTERBOX_DIR")
                if local:
                    ChatterboxEngine._model = ChatterboxMultilingualTTS.from_local(local, device)
                else:
                    ChatterboxEngine._model = ChatterboxMultilingualTTS.from_pretrained(device=device)
            return ChatterboxEngine._model

    def synthesize(self, text, params: SynthParams, reference=None, ref_text=None, cache_path=None):
        if reference is None:
            raise EngineUnavailable("Chatterbox needs a voice profile (reference recording).")
        import torch
        from chatterbox.mtl_tts import Conditionals

        model = self._load()
        if params.seed is not None:
            torch.manual_seed(params.seed)
        with self._lock:
            # Reuse cached speaker conditioning: no re-processing of the reference each time.
            if cache_path is not None and Path(cache_path).exists():
                model.conds = Conditionals.load(cache_path, map_location="cpu").to(model.device)
            else:
                model.prepare_conditionals(str(reference), exaggeration=params.emotion)
                if cache_path is not None:
                    model.conds.save(cache_path)
            wav = model.generate(
                text,
                language_id=params.language,
                exaggeration=params.emotion,
                cfg_weight=params.cfg_weight,
                temperature=params.temperature,
            )
        return wav.squeeze(0).detach().cpu().numpy().astype(np.float32), int(model.sr)
