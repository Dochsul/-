"""Common engine interface. Every TTS backend is a plug-in implementing TTSEngine."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass
class SynthParams:
    language: str = "ru"          # ru | fr | en (ISO 639-1)
    speed: float = 1.0            # 0.5 - 2.0, applied after synthesis (pitch preserved)
    emotion: float = 0.5          # expressiveness 0.25 - 2.0 (Chatterbox "exaggeration")
    cfg_weight: float = 0.5       # pacing/adherence; lower = slower, more deliberate (Chatterbox)
    temperature: float = 0.8
    seed: int | None = None
    sentence_pause: float = 0.25  # silence between chunks, seconds
    extra: dict = field(default_factory=dict)


@dataclass
class EngineInfo:
    id: str
    name: str
    code_license: str
    weights_license: str
    commercial_use: str
    voice_cloning: bool
    languages: list[str]
    min_hardware: str
    notes: str = ""
    available: bool = False
    status: str = ""


class EngineUnavailable(RuntimeError):
    pass


class TTSEngine(ABC):
    info: EngineInfo

    @classmethod
    @abstractmethod
    def check(cls) -> tuple[bool, str]:
        """(available, human-readable status). Must be cheap: no model loading."""

    @abstractmethod
    def synthesize(self, text: str, params: SynthParams, reference: Path | None = None,
                   ref_text: str | None = None, cache_path: Path | None = None) -> tuple[np.ndarray, int]:
        """Return (mono float32 waveform, sample_rate)."""

    @classmethod
    def describe(cls) -> EngineInfo:
        ok, status = cls.check()
        info = EngineInfo(**{**cls.info.__dict__})
        info.available, info.status = ok, status
        return info


def pick_device() -> str:
    try:
        import torch
    except ImportError:
        return "cpu"
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"
