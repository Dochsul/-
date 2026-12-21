import shutil

import numpy as np
import pytest
import soundfile as sf

from aina_voice.config import load_settings

needs_espeak = pytest.mark.skipif(shutil.which("espeak-ng") is None, reason="espeak-ng not installed")


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("AINA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("AINA_TOKEN", raising=False)
    monkeypatch.delenv("AINA_TTS_ENGINE", raising=False)
    return load_settings()


@pytest.fixture
def voice_wav(tmp_path):
    """12 s synthetic 'voice-like' signal with background noise (stands in for a user recording)."""
    sr = 24000
    t = np.arange(int(12 * sr)) / sr
    f0 = 180 + 30 * np.sin(2 * np.pi * 0.7 * t)
    phase = 2 * np.pi * np.cumsum(f0) / sr
    voiced = sum(np.sin(k * phase) / k for k in range(1, 8)) * (0.5 + 0.5 * np.sin(2 * np.pi * 3 * t) ** 2)
    rng = np.random.default_rng(0)
    sig = 0.25 * voiced / np.max(np.abs(voiced)) + 0.02 * rng.standard_normal(len(t))
    path = tmp_path / "my_voice.wav"
    sf.write(path, sig.astype(np.float32), sr)
    return path
