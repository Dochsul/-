"""Image worker - runs in the ML virtualenv (diffusers >= 0.39). JSON jobs on stdin, results on stdout.

Model: FLUX.2 [klein] 4B (Apache-2.0, https://huggingface.co/black-forest-labs/FLUX.2-klein-4B):
text-to-image AND reference-image editing (multi-reference), 4-step distilled.

Memory plan for a 16 GB CPU machine: the Qwen3 text encoder (~8 GB bf16) and the transformer
(~8 GB bf16) never sit in RAM together: prompts are encoded first, the encoder is freed, then
the transformer + VAE are loaded. On a GPU with >= 16 GB both stay loaded.
"""

from __future__ import annotations

import gc
import json
import os
import resource
import sys
import time


def main() -> int:
    out = sys.stdout
    sys.stdout = sys.stderr
    import torch
    from PIL import Image
    from diffusers import Flux2KleinPipeline
    from transformers import AutoTokenizer, Qwen3ForCausalLM

    model_dir = os.environ["AINA_FLUX2_DIR"]
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16
    torch.set_num_threads(int(os.environ.get("OMP_NUM_THREADS", os.cpu_count() or 4)))
    low_mem = device == "cpu" or os.environ.get("AINA_IMAGE_LOWMEM") == "1"
    print(json.dumps({"ready": True, "device": device, "low_mem": low_mem}), file=out, flush=True)

    pipe = None
    for line in sys.stdin:
        if not line.strip():
            continue
        job = json.loads(line)
        t0 = time.time()
        try:
            prompts = job["prompts"]
            # 1) text encoding (encoder alone in memory)
            if low_mem and pipe is not None:  # never hold encoder and transformer together
                pipe = None
                gc.collect()
            if True:
                tok = AutoTokenizer.from_pretrained(model_dir, subfolder="tokenizer")
                te = Qwen3ForCausalLM.from_pretrained(model_dir, subfolder="text_encoder", torch_dtype=dtype).to(device)
                enc = Flux2KleinPipeline.from_pretrained(model_dir, text_encoder=te, tokenizer=tok, transformer=None,
                                                         vae=None, torch_dtype=dtype)
                with torch.inference_mode():
                    embeds = [enc.encode_prompt(p, device=device)[0].cpu() for p in prompts]
                del enc, te
                gc.collect()
            t_text = time.time() - t0
            # 2) transformer + VAE
            if pipe is None:
                pipe = Flux2KleinPipeline.from_pretrained(model_dir, text_encoder=None, tokenizer=None,
                                                          torch_dtype=dtype).to(device)
            refs = [Image.open(p).convert("RGB") for p in job.get("references", [])] or None
            paths = []
            for i, emb in enumerate(embeds):
                g = torch.Generator("cpu").manual_seed(int(job.get("seed", 0)) + i)
                with torch.inference_mode():
                    img = pipe(image=refs, prompt_embeds=emb.to(device), height=job["height"], width=job["width"],
                               num_inference_steps=job.get("steps", 4), guidance_scale=job.get("guidance", 1.0),
                               generator=g).images[0]
                p = os.path.join(job["out_dir"], f"{job.get('name', 'image')}_{i + 1:02d}.png")
                os.makedirs(job["out_dir"], exist_ok=True)
                img.save(p)
                paths.append(p)
            res = {"ok": True, "paths": paths, "seconds": round(time.time() - t0, 1),
                   "text_seconds": round(t_text, 1),
                   "peak_rss_gb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 2)}
        except Exception as exc:
            res = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "seconds": round(time.time() - t0, 1)}
        print(json.dumps(res), file=out, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
