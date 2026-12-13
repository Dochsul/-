"""Video worker - runs in the ML virtualenv (diffusers >= 0.39). JSON jobs on stdin, results on stdout.

Model: FastWan2.2-TI2V-5B (Apache-2.0, https://huggingface.co/FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers),
a 3-step DMD distillation of Wan2.2-TI2V-5B (Apache-2.0). One model does text->video AND image->video
(the image becomes the first frame). The original Wan2.2-TI2V-5B (30-50 steps + CFG) also works here:
set AINA_WAN_SAMPLER=standard.

Jobs:
  {"op": "encode", "prompts": [...], "out": "embeds.pt"}            text encoder only (UMT5-XXL, ~11 GB bf16)
  {"op": "generate", "prompt" | "embeds": path, "image"?: path,
   "width", "height", "frames", "seed", "out": "clip.mp4", "fps"}   transformer + VAE only
On a 16 GB CPU machine the text encoder and the transformer never sit in RAM together.

Env: AINA_WAN_DIR (transformer/vae/scheduler), AINA_WAN_TEXT_DIR (text_encoder/tokenizer, default = AINA_WAN_DIR).
"""

from __future__ import annotations

import gc
import json
import os
import resource
import sys
import time

DMD_STEPS = (1000, 757, 522)  # FastVideo FastWan2_2_TI2V_5B_Config: warped DMD steps, flow_shift 5.0


def dmd_scheduler_cls():
    import torch
    from diffusers import FlowMatchEulerDiscreteScheduler

    class DMDScheduler(FlowMatchEulerDiscreteScheduler):
        """Few-step DMD sampling as in FastVideo: at each step predict the clean latent
        x0 = x_t - sigma * v, then re-noise it to the next (warped) timestep."""

        order = 1

        def set_timesteps(self, num_inference_steps=None, device=None, **kw):
            full = FlowMatchEulerDiscreteScheduler(num_train_timesteps=1000, shift=self.config.shift)
            warped = torch.cat([full.timesteps.float(), torch.zeros(1)])
            self.timesteps = warped[[1000 - s for s in DMD_STEPS]].to(device)
            self.sigmas = torch.cat([self.timesteps.cpu() / 1000.0, torch.zeros(1)])
            self.num_inference_steps = len(DMD_STEPS)
            self._step_index = 0
            self._gen = torch.Generator("cpu").manual_seed(int(os.environ.get("AINA_WAN_SEED", "0")) + 1)

        def step(self, model_output, timestep, sample, return_dict=False, **kw):
            i = self._step_index
            s, s_next = self.sigmas[i].item(), self.sigmas[i + 1].item()
            x0 = sample.float() - s * model_output.float()
            if s_next > 0:
                noise = torch.randn(x0.shape, generator=self._gen, dtype=torch.float32).to(x0.device)
                x0 = (1 - s_next) * x0 + s_next * noise
            self._step_index += 1
            out = x0.to(sample.dtype)
            return (out,) if not return_dict else type("R", (), {"prev_sample": out})()

    return DMDScheduler


def write_mp4(frames, path: str, fps: int = 24) -> None:
    """frames: list of PIL images or float arrays in [0, 1] (H, W, 3). H.264 via ffmpeg (no OpenCV)."""
    import subprocess
    import numpy as np
    arr = [np.asarray(f) for f in frames]
    arr = [(np.clip(a, 0, 1) * 255).round().astype(np.uint8) if a.dtype.kind == "f" else a.astype(np.uint8)
           for a in arr]
    h, w = arr[0].shape[:2]
    proc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                             "-r", str(fps), "-i", "-", "-c:v", "libx264", "-crf", "16", "-preset", "slow",
                             "-pix_fmt", "yuv420p", "-movflags", "+faststart", path], stdin=subprocess.PIPE)
    for a in arr:
        proc.stdin.write(a.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed to write the video")


def main() -> int:
    out = sys.stdout
    sys.stdout = sys.stderr
    import torch
    from PIL import Image
    from diffusers import AutoencoderKLWan, WanImageToVideoPipeline, WanPipeline, WanTransformer3DModel

    wan_dir = os.environ["AINA_WAN_DIR"]
    text_dir = os.environ.get("AINA_WAN_TEXT_DIR", wan_dir)
    sampler = os.environ.get("AINA_WAN_SAMPLER", "dmd")
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16
    torch.set_num_threads(int(os.environ.get("OMP_NUM_THREADS", os.cpu_count() or 4)))
    print(json.dumps({"ready": True, "device": device, "sampler": sampler}), file=out, flush=True)

    parts = {}  # transformer + vae, loaded lazily and kept between generate jobs

    def encode(prompts: list[str]) -> list:
        from transformers import AutoTokenizer, UMT5EncoderModel
        parts.clear()
        gc.collect()
        tok = AutoTokenizer.from_pretrained(text_dir, subfolder="tokenizer")
        te = UMT5EncoderModel.from_pretrained(text_dir, subfolder="text_encoder", torch_dtype=dtype).to(device)
        enc = WanPipeline(tokenizer=tok, text_encoder=te, transformer=None, vae=None, scheduler=None)
        with torch.inference_mode():
            embs = [enc.encode_prompt(p, do_classifier_free_guidance=False, device=device)[0].cpu() for p in prompts]
        del enc, te
        gc.collect()
        return embs

    for line in sys.stdin:
        if not line.strip():
            continue
        job = json.loads(line)
        t0 = time.time()
        try:
            if job["op"] == "encode":
                embs = encode(job["prompts"])
                torch.save(embs, job["out"])
                res = {"ok": True, "out": job["out"]}
            else:
                emb = torch.load(job["embeds"])[job.get("index", 0)] if job.get("embeds") else encode([job["prompt"]])[0]
                t_text = time.time() - t0
                if not parts:
                    parts["transformer"] = WanTransformer3DModel.from_pretrained(wan_dir, subfolder="transformer",
                                                                                 torch_dtype=dtype).to(device)
                    # On CPU the fp32 VAE decode dominated (10 of 14 min for 49 frames 640x640); bf16 cut the whole
                    # clip from 855 s to 585 s with no visible artefacts, so it is the CPU default.
                    vae_default = "bf16" if device == "cpu" else "fp32"
                    vae_dtype = torch.bfloat16 if os.environ.get("AINA_WAN_VAE_DTYPE", vae_default) == "bf16" \
                        else torch.float32
                    parts["vae"] = AutoencoderKLWan.from_pretrained(wan_dir, subfolder="vae",
                                                                    torch_dtype=vae_dtype).to(device)
                os.environ["AINA_WAN_SEED"] = str(job.get("seed", 0))
                if sampler == "dmd":
                    sched = dmd_scheduler_cls()(num_train_timesteps=1000, shift=5.0)
                    steps, guidance = len(DMD_STEPS), 1.0
                else:
                    from diffusers import UniPCMultistepScheduler
                    sched = UniPCMultistepScheduler.from_pretrained(wan_dir, subfolder="scheduler")
                    steps, guidance = job.get("steps", 30), job.get("guidance", 5.0)
                common = dict(tokenizer=None, text_encoder=None, transformer=parts["transformer"], vae=parts["vae"],
                              scheduler=sched)
                g = torch.Generator("cpu").manual_seed(int(job.get("seed", 0)))
                kw = dict(prompt_embeds=emb.to(device, dtype), height=job["height"], width=job["width"],
                          num_frames=job["frames"], num_inference_steps=steps, guidance_scale=guidance, generator=g)
                with torch.inference_mode():
                    if job.get("image"):
                        pipe = WanImageToVideoPipeline(image_encoder=None, image_processor=None, expand_timesteps=True,
                                                       **common)
                        img = Image.open(job["image"]).convert("RGB").resize((job["width"], job["height"]))
                        frames = pipe(image=img, **kw).frames[0]
                    else:
                        pipe = WanPipeline(expand_timesteps=True, **common)
                        frames = pipe(**kw).frames[0]
                os.makedirs(os.path.dirname(job["out"]) or ".", exist_ok=True)
                write_mp4(frames, job["out"], fps=job.get("fps", 24))
                res = {"ok": True, "out": job["out"], "frames": len(frames), "text_seconds": round(t_text, 1)}
            res.update(seconds=round(time.time() - t0, 1),
                       peak_rss_gb=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 2))
        except Exception as exc:
            import traceback
            traceback.print_exc()
            res = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "seconds": round(time.time() - t0, 1)}
        print(json.dumps(res), file=out, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
