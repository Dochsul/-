"""Automatic quality control of synthesized narration, fully local.

Every chunk the engine produces is measured, and a chunk that fails is generated again with another
seed (best of N). Nothing leaves the machine: speech recognition (faster-whisper, MIT) and speaker
embeddings (SpeechBrain ECAPA, Apache-2.0) run on CPU.

Measures per chunk:
  wer           — words the recogniser heard differently from the text (pronunciation / skipped words);
  sim           — cosine similarity of the speaker embedding to the owner's reference recording (timbre);
  wps           — words per second (tempo; too fast reads as a robot, too slow as stretched vowels);
  jumps_per_s   — pitch leaps over 3 semitones within 10 ms (squeaks, unnatural rises);
  final_fall_st — how far the pitch falls at the end of a statement, semitones (positive = falls);
  max_pause_s   — the longest silence inside the chunk (hangs, breaths that are too long);
  peak          — clipping check.

The thresholds below were tuned on the owner's own recordings (docs/10-voice-quality.md).
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field

import numpy as np

SR = 16000


@dataclass
class Thresholds:
    max_wer: float = 0.12
    min_sim: float = 0.70
    min_wps: float = 1.6
    max_wps: float = 3.6
    max_jumps_per_s: float = 1.5
    min_final_fall_st: float = -1.0   # a statement may end flat, but not rising by more than 1 semitone
    max_pause_s: float = 1.2
    max_peak: float = 0.99


@dataclass
class ChunkScore:
    wer: float
    sim: float | None
    wps: float
    jumps_per_s: float
    final_fall_st: float
    max_pause_s: float
    peak: float
    heard: str
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems

    def penalty(self) -> float:
        """Lower is better; used to pick the best take when no take passes."""
        p = 4.0 * self.wer + len(self.problems)
        if self.sim is not None:
            p += 2.0 * max(0.0, 0.85 - self.sim)
        p += 0.3 * self.jumps_per_s + 0.2 * max(0.0, -self.final_fall_st)
        return round(p, 3)

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in ("wer", "sim", "wps", "jumps_per_s", "final_fall_st",
                                              "max_pause_s", "peak", "heard", "problems")}


def _words(t: str) -> list[str]:
    t = t.replace("\u0301", "").replace("+", "").lower().replace("ё", "е")
    return re.findall(r"\w+", t)


def wer(ref: str, hyp: str) -> float:
    r, h = _words(ref), _words(hyp)
    d = np.arange(len(h) + 1)
    for i in range(1, len(r) + 1):
        prev, d[0] = d.copy(), i
        for j in range(1, len(h) + 1):
            d[j] = min(prev[j] + 1, d[j - 1] + 1, prev[j - 1] + (r[i - 1] != h[j - 1]))
    return round(float(d[len(h)]) / max(1, len(r)), 3)


def available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        import librosa  # noqa: F401
        return True
    except ImportError:
        return False


def _to16k(wav: np.ndarray, sr: int) -> np.ndarray:
    import librosa
    wav = np.asarray(wav, dtype=np.float32)
    return wav if sr == SR else librosa.resample(wav, orig_sr=sr, target_sr=SR)


def prosody(a: np.ndarray) -> tuple[float, float, float, float]:
    """(jumps_per_s, final_fall_st, max_pause_s, voiced_seconds) of a 16 kHz signal."""
    import librosa
    f0, vf, _ = librosa.pyin(a, fmin=70, fmax=500, sr=SR, frame_length=1024, hop_length=160)
    st = 12 * np.log2(f0[vf] / 100.0) if vf.any() else np.zeros(1)
    voiced = float(np.sum(vf)) * 0.01 + 1e-6
    jumps = int(np.sum(np.abs(np.diff(st)) > 3.0)) if len(st) > 2 else 0
    fall = float(np.median(st[-100:-25]) - np.median(st[-25:])) if len(st) > 120 else 0.0
    # longest silence between the first and last speech frame
    rms = librosa.feature.rms(y=a, frame_length=400, hop_length=160)[0]
    speech = rms > max(1e-4, 0.1 * np.percentile(rms, 95))
    idx = np.flatnonzero(speech)
    longest = run = 0
    if idx.size:
        for s in speech[idx[0]:idx[-1] + 1]:
            run = 0 if s else run + 1
            longest = max(longest, run)
    return round(jumps / voiced, 2), round(fall, 2), round(longest * 0.01, 2), voiced


class NarrationQC:
    _lock = threading.Lock()
    _asr = None
    _enc = None

    def __init__(self, reference_wav: str | None = None, thresholds: Thresholds | None = None,
                 asr_size: str = "medium", ecapa_dir: str | None = None):
        self.t = thresholds or Thresholds()
        self.asr_size = asr_size
        self.ecapa_dir = ecapa_dir
        self.ref_emb = None
        if reference_wav:
            import soundfile as sf
            wav, sr = sf.read(reference_wav, dtype="float32", always_2d=False)
            if wav.ndim > 1:
                wav = wav.mean(axis=1)
            self.ref_emb = self._embed(_to16k(wav, sr))

    def _models(self):
        with self._lock:
            if NarrationQC._asr is None:
                from faster_whisper import WhisperModel
                NarrationQC._asr = WhisperModel(self.asr_size, device="cpu", compute_type="int8")
            if NarrationQC._enc is None:
                try:
                    from speechbrain.inference.speaker import EncoderClassifier
                    NarrationQC._enc = EncoderClassifier.from_hparams(
                        "speechbrain/spkrec-ecapa-voxceleb", savedir=self.ecapa_dir,
                        run_opts={"device": "cpu"})
                except Exception:          # speaker check is optional; WER and prosody still run
                    NarrationQC._enc = False
        return NarrationQC._asr, NarrationQC._enc

    def _embed(self, a: np.ndarray):
        _, enc = self._models()
        if not enc:
            return None
        import torch
        with torch.no_grad():
            return enc.encode_batch(torch.from_numpy(a)[None]).squeeze().numpy()

    def score(self, wav: np.ndarray, sr: int, text: str, language: str = "ru") -> ChunkScore:
        a = _to16k(wav, sr)
        asr, _ = self._models()
        segs, _ = asr.transcribe(a, language=language, beam_size=5)
        heard = " ".join(s.text for s in segs).strip()
        sim = None
        if self.ref_emb is not None:
            e = self._embed(a)
            if e is not None:
                sim = round(float(e @ self.ref_emb / np.linalg.norm(e) / np.linalg.norm(self.ref_emb)), 3)
        jumps, fall, pause, _ = prosody(a)
        dur = len(a) / SR
        n_words = len(_words(text))
        sc = ChunkScore(wer(text, heard), sim, round(n_words / max(dur, 1e-3), 2), jumps, fall, pause,
                        round(float(np.max(np.abs(a))) if a.size else 0.0, 3), heard)
        t = self.t
        if sc.wer > t.max_wer:
            sc.problems.append("pronunciation")
        if sim is not None and sim < t.min_sim:
            sc.problems.append("timbre")
        if n_words >= 4 and not (t.min_wps <= sc.wps <= t.max_wps):
            sc.problems.append("tempo")
        if jumps > t.max_jumps_per_s:
            sc.problems.append("pitch_jumps")
        if text.rstrip().endswith(".") and n_words >= 4 and fall < t.min_final_fall_st:
            sc.problems.append("rising_end")
        if pause > t.max_pause_s:
            sc.problems.append("long_pause")
        if sc.peak > t.max_peak:
            sc.problems.append("clipping")
        return sc


def best_of(generate, qc: NarrationQC, text: str, tries: int = 3, language: str = "ru", seed0: int = 1):
    """generate(seed) -> (wav, sr). Returns (wav, sr, score, attempts): the first take that passes, or the
    take with the lowest penalty when none does. Only the failing chunk is regenerated."""
    best = None
    for k in range(max(1, tries)):
        wav, sr = generate(seed0 + 101 * k)
        sc = qc.score(wav, sr, text, language)
        if best is None or sc.penalty() < best[2].penalty():
            best = (wav, sr, sc)
        if sc.ok:
            return wav, sr, sc, k + 1
    return best[0], best[1], best[2], max(1, tries)
