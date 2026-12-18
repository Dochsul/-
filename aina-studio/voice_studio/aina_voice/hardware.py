"""Hardware detection + model recommendation. Run on the machine that will generate:
    python -m aina_voice.cli hardware
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path


def _ram_gb() -> float | None:
    try:
        if platform.system() == "Darwin":
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout
            return round(int(out) / 1024**3, 1)
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 1024**2, 1)
    except Exception:  # noqa: BLE001
        pass
    return None


def _nvidia() -> list[dict]:
    if not shutil.which("nvidia-smi"):
        return []
    proc = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                           "--format=csv,noheader,nounits"], capture_output=True, text=True)
    gpus = []
    for line in proc.stdout.strip().splitlines():
        name, mem, drv = [x.strip() for x in line.split(",")]
        gpus.append({"name": name, "vram_gb": round(int(mem) / 1024, 1), "driver": drv})
    return gpus


def detect(data_dir: Path | None = None) -> dict:
    system = platform.system()
    apple_silicon = system == "Darwin" and platform.machine() == "arm64"
    gpus = _nvidia()
    torch_info = {"installed": False}
    try:
        import torch
        torch_info = {"installed": True, "version": torch.__version__,
                      "cuda": torch.cuda.is_available(),
                      "mps": bool(getattr(torch.backends, "mps", None) and torch.backends.mps.is_available())}
    except ImportError:
        pass
    disk_free = shutil.disk_usage(data_dir or Path.home()).free / 1024**3
    info = {
        "os": f"{system} {platform.release()}",
        "machine": platform.machine(),
        "cpu_cores": os.cpu_count(),
        "ram_gb": _ram_gb(),
        "nvidia_gpus": gpus,
        "apple_silicon": apple_silicon,
        "torch": torch_info,
        "disk_free_gb": round(disk_free, 1),
        "ffmpeg": bool(shutil.which("ffmpeg")),
    }
    info["recommendation"] = recommend(info)
    return info


def recommend(info: dict) -> dict:
    vram = max((g["vram_gb"] for g in info["nvidia_gpus"]), default=0)
    ram = info.get("ram_gb") or 0
    if vram >= 10:
        tier, voice, note = "gpu-high", ["qwen3 (1.7B)", "chatterbox"], "Full quality; video models (Wan2.2 5B, LTX) also feasible."
    elif vram >= 6:
        tier, voice, note = "gpu-mid", ["chatterbox", "qwen3 (0.6B)"], "Voice OK at full quality; video needs quantised models."
    elif info.get("apple_silicon"):
        tier = "apple-silicon"
        voice = ["chatterbox (MPS)", "qwen3 0.6B (CPU/MPS)"]
        note = f"Voice works locally ({ram} GB unified memory). Video generation: use a rented GPU server."
    else:
        tier, voice = "cpu-only", ["chatterbox (CPU, ~5-20x slower than real time)", "qwen3 0.6B (CPU)"]
        note = "Voice possible but slow. For video, connect a GPU server (own or rented, only with your approval)."
    warnings = []
    if info["disk_free_gb"] < 30:
        warnings.append("Less than 30 GB free: model weights need 5-20 GB for voice, 30-100 GB for video.")
    if ram and ram < 12:
        warnings.append("Less than 12 GB RAM: use the 0.6B Qwen3 model.")
    if not info["ffmpeg"]:
        warnings.append("FFmpeg missing: install it (required).")
    return {"tier": tier, "voice_engines": voice, "note": note, "warnings": warnings}
