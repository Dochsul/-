"""Audio utilities built on FFmpeg + numpy/soundfile.

- clean(): noise reduction + high-pass + loudness normalisation (EBU R128)
- export(): WAV (PCM 24-bit) and MP3 (LAME VBR)
- concat(): join segments with explicit silences
- change_speed(): tempo change without pitch shift (atempo)
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

LOUDNESS_TARGET = -16.0  # LUFS, standard for voice-over / social platforms


class AudioError(RuntimeError):
    pass


def require_ffmpeg() -> None:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise AudioError("FFmpeg not found. Install it: macOS `brew install ffmpeg`, Ubuntu `apt install ffmpeg`.")


def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise AudioError(f"ffmpeg failed: {proc.stderr.strip()[-800:]}")


def duration(path: str | Path) -> float:
    require_ffmpeg()
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise AudioError(f"Cannot read audio file: {path}")
    try:
        return float(json.loads(proc.stdout)["format"]["duration"])
    except (KeyError, ValueError) as exc:
        raise AudioError(f"Cannot read duration of {path}") from exc


def to_wav(src: str | Path, dst: str | Path, sr: int = 24000, mono: bool = True) -> Path:
    """Decode any format FFmpeg understands (m4a from iPhone, mp3, ogg, wav...) to PCM WAV."""
    require_ffmpeg()
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-ar", str(sr)]
    if mono:
        cmd += ["-ac", "1"]
    cmd += ["-c:a", "pcm_s16le", str(dst)]
    _run(cmd)
    return Path(dst)


def noise_floor_db(wav: np.ndarray, sr: int, frame_ms: int = 30) -> float:
    """Noise floor estimate: RMS level (dBFS) of the quietest 10% of frames (pauses between words)."""
    n = max(int(sr * frame_ms / 1000), 1)
    frames = wav[: len(wav) // n * n].reshape(-1, n)
    if len(frames) == 0:
        return -90.0
    rms = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1)) + 1e-9
    return float(20 * np.log10(np.percentile(rms, 10)))


def clean(src: str | Path, dst: str | Path, denoise: bool = True, normalize: bool = True,
          sr: int = 24000) -> Path:
    """Remove rumble and background noise, normalise loudness."""
    require_ffmpeg()
    filters = ["highpass=f=70"]
    if denoise:
        # afftdn only works when told the real noise level (its auto-tracking was measured
        # to do nothing on steady noise), so estimate it from the recording's pauses first.
        decoded = Path(dst).with_suffix(".decode.wav")
        to_wav(src, decoded, sr=sr)
        floor = noise_floor_db(*read(decoded))
        decoded.unlink(missing_ok=True)
        if floor > -75:  # below that the recording is already clean
            filters.append(f"afftdn=nr=20:nf={max(min(floor + 3, -20), -80):.1f}")
    if normalize:
        filters.append(f"loudnorm=I={LOUDNESS_TARGET}:TP=-1.5:LRA=11")
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-af", ",".join(filters),
          "-ar", str(sr), "-ac", "1", "-c:a", "pcm_s16le", str(dst)])
    return Path(dst)


def change_speed(src: str | Path, dst: str | Path, speed: float) -> Path:
    if not 0.5 <= speed <= 2.0:
        raise AudioError("speed must be between 0.5 and 2.0")
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-af", f"atempo={speed:.3f}", str(dst)])
    return Path(dst)


def export(src_wav: str | Path, out_base: str | Path, formats: tuple[str, ...] = ("wav", "mp3"),
           normalize: bool = True) -> dict[str, Path]:
    """Export to the requested formats. Returns {format: path}."""
    require_ffmpeg()
    out_base = Path(out_base)
    result: dict[str, Path] = {}
    af = ["-af", f"loudnorm=I={LOUDNESS_TARGET}:TP=-1.5:LRA=11"] if normalize else []
    for fmt in formats:
        dst = out_base.with_suffix(f".{fmt}")
        if fmt == "wav":
            _run(["ffmpeg", "-y", "-v", "error", "-i", str(src_wav), *af, "-ar", "48000",
                  "-c:a", "pcm_s24le", str(dst)])
        elif fmt == "mp3":
            _run(["ffmpeg", "-y", "-v", "error", "-i", str(src_wav), *af, "-ar", "44100",
                  "-c:a", "libmp3lame", "-q:a", "2", str(dst)])
        else:
            raise AudioError(f"Unsupported format: {fmt} (use wav or mp3)")
        result[fmt] = dst
    return result


def silence(seconds: float, sr: int) -> np.ndarray:
    return np.zeros(int(max(seconds, 0.0) * sr), dtype=np.float32)


def resample(wav: np.ndarray, sr_from: int, sr_to: int) -> np.ndarray:
    if sr_from == sr_to or len(wav) == 0:
        return wav.astype(np.float32)
    n = int(round(len(wav) * sr_to / sr_from))
    x_old = np.linspace(0.0, 1.0, num=len(wav), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n, endpoint=False)
    return np.interp(x_new, x_old, wav).astype(np.float32)


def concat(segments: list[np.ndarray], sr: int) -> np.ndarray:
    if not segments:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate([s.astype(np.float32).reshape(-1) for s in segments])


def read(path: str | Path) -> tuple[np.ndarray, int]:
    data, sr = sf.read(str(path), dtype="float32", always_2d=False)
    if data.ndim > 1:
        data = data.mean(axis=1)
    return data, sr


def write(path: str | Path, wav: np.ndarray, sr: int) -> Path:
    peak = float(np.max(np.abs(wav))) if len(wav) else 0.0
    if peak > 1.0:
        wav = wav / peak
    sf.write(str(path), wav, sr, subtype="PCM_16")
    return Path(path)
