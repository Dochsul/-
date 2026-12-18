"""Runs INSIDE the ACE-Step virtualenv (Python 3.11-3.12). Reads JSON jobs on stdin, one per
line, writes one JSON result per line to stdout. The model is loaded once and reused.

ACE-Step 1.5 - MIT licence (code and weights), https://huggingface.co/ACE-Music/Ace-Step1.5
"""

from __future__ import annotations

import contextlib
import json
import os
import resource
import sys
import time


def torch_fp32():
    import torch
    return torch.float32


def main() -> int:
    ckpt = os.environ["ACESTEP_CHECKPOINTS_DIR"]
    root = os.environ["ACESTEP_PROJECT_ROOT"]
    device = os.environ.get("AINA_MUSIC_DEVICE", "auto")
    os.environ.setdefault("ACESTEP_VAE_DECODE_CHUNK_SIZE", "64")  # keeps CPU peak RAM < 14 GB
    out = sys.stdout
    sys.stdout = sys.stderr  # library prints go to the log, results to the real stdout
    t0 = time.time()
    from acestep.handler import AceStepHandler
    from acestep.inference import GenerationConfig, GenerationParams, generate_music
    from acestep.llm_inference import LLMHandler

    if device == "auto":
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
    dit = AceStepHandler()
    msg, ok = dit.initialize_service(project_root=root, config_path=os.environ.get("AINA_ACE_MODEL", "acestep-v15-turbo"),
                                     device=device)
    if not ok:
        print(json.dumps({"ok": False, "error": f"model init failed: {msg[:500]}"}), file=out, flush=True)
        return 1
    if device == "cpu" and os.environ.get("AINA_ACE_BF16", "1") == "1":
        # ACE-Step keeps fp32 on CPU; bf16 halves RAM (fits the 5 Hz LM in 16 GB) and is fast on
        # CPUs with AVX512-BF16/AMX. The VAE stays fp32 for clean audio.
        import torch
        dit.model = dit.model.to(torch.bfloat16)
        if getattr(dit, "text_encoder", None) is not None:
            dit.text_encoder = dit.text_encoder.to(torch.bfloat16)
        dit.dtype = torch.bfloat16
        import gc
        gc.collect()
    llm = LLMHandler()  # 5 Hz LM "thinking": better structure, melody and diction (+~4 GB RAM)
    use_lm = os.environ.get("AINA_ACE_LM", "auto")
    ram_gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    # LM "thinking" is what makes non-English (e.g. Russian) lyrics intelligible; needs ~14 GB on CPU in bf16
    if use_lm == "1" or (use_lm == "auto" and (device != "cpu" or (ram_gb >= 14 and dit.dtype != torch_fp32()))):
        lm_kw = {}
        if device == "cpu" and dit.dtype != getattr(__import__("torch"), "float32"):
            # The library loads the LM in fp32 first (7 GB) and casts afterwards: load it in bf16 directly
            # so DiT + LM fit in 16 GB of RAM.
            import torch
            import acestep.llm_inference as li
            base = li.AutoModelForCausalLM

            class _Bf16Loader:
                @staticmethod
                def from_pretrained(*a, **kw):
                    kw.setdefault("torch_dtype", torch.bfloat16)
                    kw.setdefault("low_cpu_mem_usage", True)
                    return base.from_pretrained(*a, **kw)

            li.AutoModelForCausalLM = _Bf16Loader
            lm_kw["dtype"] = torch.bfloat16
        with contextlib.suppress(Exception):
            llm.initialize(checkpoint_dir=ckpt, lm_model_path="acestep-5Hz-lm-1.7B", backend="pt", device=device,
                           **lm_kw)
    print(json.dumps({"ready": True, "device": device, "lm": bool(getattr(llm, "llm_initialized", False)),
                      "load_s": round(time.time() - t0, 1)}), file=out, flush=True)

    for line in sys.stdin:
        if not line.strip():
            continue
        job = json.loads(line)
        t1 = time.time()
        try:
            think = bool(getattr(llm, "llm_initialized", False))
            p = GenerationParams(caption=job["caption"], lyrics=job["lyrics"], instrumental=job["instrumental"],
                                 vocal_language=job["language"], bpm=job.get("bpm"), keyscale=job.get("keyscale", ""),
                                 duration=job["duration"], inference_steps=job.get("steps", 8), seed=job["seed"],
                                 shift=3.0, thinking=think, use_cot_caption=False, use_cot_language=False,
                                 fade_out_duration=job.get("fade_out", 1.5))
            cfg = GenerationConfig(batch_size=1, use_random_seed=False, seeds=[job["seed"]], audio_format="wav")
            r = generate_music(dit, llm, p, cfg, save_dir=job["out_dir"])
            paths = [a["path"] if isinstance(a, dict) else str(a) for a in (r.audios or [])]
            res = {"ok": bool(r.success and paths), "path": paths[0] if paths else None,
                   "error": None if r.success else str(getattr(r, "error", "failed")),
                   "seconds": round(time.time() - t1, 1),
                   "peak_rss_gb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 2)}
        except Exception as exc:  # report, keep the worker alive
            res = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "seconds": round(time.time() - t1, 1)}
        print(json.dumps(res), file=out, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
