"""Qwen3-TTS Base (Alibaba Qwen) — 3-second voice cloning, 10 languages incl. ru/fr/en.

Code + weights: Apache-2.0. Models: Qwen/Qwen3-TTS-12Hz-1.7B-Base (quality),
Qwen/Qwen3-TTS-12Hz-0.6B-Base (lighter). Choose with AINA_QWEN_MODEL (HF id or local dir).
Install: pip install qwen-tts

Best similarity uses "ICL mode": give the profile the exact transcript of the reference
recording (ref_text). Without it the engine falls back to speaker-embedding-only mode.
"""

from __future__ import annotations

import importlib.util
import os
import threading
from pathlib import Path

import numpy as np

from .base import EngineInfo, EngineUnavailable, SynthParams, TTSEngine, pick_device

LANG_NAMES = {"ru": "russian", "fr": "french", "en": "english", "de": "german", "es": "spanish",
              "it": "italian", "pt": "portuguese", "zh": "chinese", "ja": "japanese", "ko": "korean"}


class Qwen3Engine(TTSEngine):
    info = EngineInfo(
        id="qwen3",
        name="Qwen3-TTS Base (Alibaba Qwen)",
        code_license="Apache-2.0",
        weights_license="Apache-2.0",
        commercial_use="Yes",
        voice_cloning=True,
        languages=["ru", "fr", "en", "+7 more"],
        min_hardware="1.7B: NVIDIA GPU 8+ GB VRAM; 0.6B: 4+ GB VRAM or CPU (slow)",
        notes="Clones from 3 s of audio; best with the reference transcript (ICL mode).",
    )

    _model = None
    _lock = threading.Lock()

    @classmethod
    def check(cls) -> tuple[bool, str]:
        if importlib.util.find_spec("qwen_tts") is None:
            return False, "not installed (pip install qwen-tts)"
        model = os.environ.get("AINA_QWEN_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-Base")
        if Path(model).is_dir():
            return True, f"local weights: {model}"
        return True, f"installed; {model} downloads from huggingface.co on first use"

    def _load(self):
        with self._lock:
            if Qwen3Engine._model is None:
                ok, status = self.check()
                if not ok:
                    raise EngineUnavailable(f"Qwen3-TTS unavailable: {status}")
                import torch
                from qwen_tts import Qwen3TTSModel
                device = pick_device()
                dtype = torch.bfloat16 if device == "cuda" else torch.float32
                Qwen3Engine._model = Qwen3TTSModel.from_pretrained(
                    os.environ.get("AINA_QWEN_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-Base"),
                    device_map=device if device != "cuda" else "cuda:0",
                    dtype=dtype,
                )
            return Qwen3Engine._model

    def _prompt(self, model, reference: Path, ref_text: str | None, cache_path: Path | None):
        """Voice-clone prompt, cached per profile. The cache records which model made it:
        a prompt from the 0.6B model (1024-d speaker vector) crashes the 1.7B model (2048-d)."""
        import torch
        from qwen_tts import VoiceClonePromptItem

        model_id = os.environ.get("AINA_QWEN_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-Base")
        if cache_path is not None and Path(cache_path).exists():
            data = torch.load(cache_path, map_location="cpu", weights_only=False)
            if isinstance(data, dict) and data.get("model") == model_id:
                return [VoiceClonePromptItem(**d) for d in data["items"]]
        items = model.create_voice_clone_prompt(
            ref_audio=str(reference),
            ref_text=ref_text,
            x_vector_only_mode=not bool(ref_text),
        )
        if cache_path is not None:
            torch.save({"model": model_id, "items": [dict(i.__dict__) for i in items]}, cache_path)
        return items

    def synthesize(self, text, params: SynthParams, reference=None, ref_text=None, cache_path=None):
        if reference is None:
            raise EngineUnavailable("Qwen3-TTS Base needs a voice profile (reference recording).")
        import torch

        lang = LANG_NAMES.get(params.language)
        if lang is None:
            raise EngineUnavailable(f"Qwen3-TTS does not support language '{params.language}'")
        model = self._load()
        if params.seed is not None:
            torch.manual_seed(params.seed)
        with self._lock:
            prompt = self._prompt(model, Path(reference), ref_text, cache_path)
            wavs, sr = model.generate_voice_clone(
                text=text, language=lang, voice_clone_prompt=prompt,
                temperature=params.temperature, do_sample=True,
            )
        return np.asarray(wavs[0], dtype=np.float32).reshape(-1), int(sr)


DESIGN_MODEL = "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"


def design_voice(text: str, instruct: str, language: str = "ru", seed: int | None = 0,
                 model_id: str | None = None) -> tuple[np.ndarray, int]:
    """Create an ORIGINAL synthetic voice from a text description (Qwen3-TTS VoiceDesign, Apache-2.0).

    Used for cartoon characters: no real person's (or child's) voice is involved. The result is
    saved as a voice profile and then cloned with the Base model for every line, which keeps the
    character's voice identical across episodes.
    """
    if importlib.util.find_spec("qwen_tts") is None:
        raise EngineUnavailable("Voice design needs qwen-tts (pip install qwen-tts)")
    import torch
    from qwen_tts import Qwen3TTSModel

    lang = LANG_NAMES.get(language)
    if lang is None:
        raise EngineUnavailable(f"Qwen3-TTS does not support language '{language}'")
    device = pick_device()
    model = Qwen3TTSModel.from_pretrained(
        model_id or os.environ.get("AINA_QWEN_DESIGN_MODEL", DESIGN_MODEL),
        device_map="cuda:0" if device == "cuda" else device,
        dtype=torch.bfloat16 if device == "cuda" else torch.float32,
    )
    if seed is not None:
        torch.manual_seed(seed)
    wavs, sr = model.generate_voice_design(text=text, instruct=instruct, language=lang)
    return np.asarray(wavs[0], dtype=np.float32).reshape(-1), int(sr)
