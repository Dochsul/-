"""Image Studio: text-to-image, original characters with consistent multi-angle sheets,
reference-based editing, backgrounds, storyboards and upscaling (FLUX.2 [klein] 4B, Apache-2.0).

The model runs in the ML virtualenv as a worker process:
  AINA_ML_PYTHON   python with torch + diffusers >= 0.39
  AINA_FLUX2_DIR   local copy of black-forest-labs/FLUX.2-klein-4B
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from aina_voice.config import _private_dir, load_settings

WORKER = Path(__file__).with_name("worker.py")

STYLES = {
    "cgi_family": ("high-end family 3D CGI animation film still, soft global illumination, subsurface scattering, "
                   "rounded appealing shapes, expressive big eyes, detailed fur and fabric, warm cinematic lighting, "
                   "shallow depth of field, 8k render"),
    "photoreal": ("photorealistic photograph, natural light, 50mm lens, sharp focus, true-to-life colours, "
                  "fine skin and material detail"),
    "cinematic": ("cinematic film still, anamorphic lens, dramatic volumetric lighting, color graded, "
                  "atmospheric depth, 35mm film grain"),
    "editorial_clinical": ("premium editorial photography, clinical luxury, clean composition, soft daylight, "
                           "palette ivory #FAF4EE, lavender #E6D9E7, deep green #254C40, plum #392439, gold #B79559"),
    "storyboard": "clean storyboard sketch, grey marker shading, clear staging, simple lines",
    "background": "environment concept art, no characters, wide establishing view, rich depth, clean composition",
}

SIZES = {"1:1": (1024, 1024), "16:9": (1360, 768), "9:16": (768, 1360), "4:3": (1152, 864),
         "draft_1:1": (512, 512), "draft_16:9": (768, 432), "draft_9:16": (432, 768),
         "mid_16:9": (1024, 576), "mid_9:16": (576, 1024)}

ANGLES = {
    "front": "full body, front view, facing the camera, neutral friendly pose",
    "three_quarter": "full body, three-quarter view turned to the left",
    "side": "full body, side profile view facing left",
    "back": "full body, back view",
    "closeup": "tight close-up of the face only, camera very close, the head fills the whole frame, "
               "body cropped below the chin, smiling",
}


def check() -> tuple[bool, str]:
    py = Path(os.environ.get("AINA_ML_PYTHON", ""))
    d = Path(os.environ.get("AINA_FLUX2_DIR", ""))
    if not py.exists():
        return False, "AINA_ML_PYTHON not set: run image_studio/scripts/install_flux.sh"
    if not (d / "transformer").exists():
        return False, f"FLUX.2 klein weights not found in {d}"
    return True, "FLUX.2 [klein] 4B (Apache-2.0) ready"


def styled(prompt: str, style: str) -> str:
    if style not in STYLES:
        raise ValueError(f"Unknown style '{style}'. Use one of: {', '.join(STYLES)}")
    return f"{prompt.strip().rstrip('.')}. {STYLES[style]}"


class ImageStudio:
    def __init__(self, settings=None):
        self.settings = settings or load_settings()
        self.root = _private_dir(self.settings.data_dir / "images")
        self._proc = None
        self._lock = threading.Lock()

    def _worker(self):
        if self._proc is None or self._proc.poll() is not None:
            ok, msg = check()
            if not ok:
                raise RuntimeError(msg)
            log = _private_dir(self.settings.data_dir / "logs") / "image-worker.log"
            self._proc = subprocess.Popen([os.environ["AINA_ML_PYTHON"], str(WORKER)], text=True,
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(log, "a"))
            self.info = json.loads(self._proc.stdout.readline() or '{"ready": false}')
        return self._proc

    def _run(self, job: dict) -> dict:
        with self._lock:
            p = self._worker()
            p.stdin.write(json.dumps(job) + "\n")
            p.stdin.flush()
            line = p.stdout.readline()
        if not line:
            raise RuntimeError("image worker exited (out of memory?) - see ~/.aina-studio/logs/image-worker.log")
        res = json.loads(line)
        if not res.get("ok"):
            raise RuntimeError(res.get("error"))
        return res

    def _new(self, kind: str) -> Path:
        return _private_dir(self.root / f"{time.strftime('%Y%m%d-%H%M%S')}-{kind}-{uuid.uuid4().hex[:6]}")

    def precache(self, prompts: list[str], style: str = "cgi_family") -> dict:
        """Encode many prompts in one text-encoder load (needs AINA_FLUX_EMB_CACHE), so later generate()
        calls keep the transformer in memory instead of swapping models for every image."""
        return self._run({"precache": [styled(p, style) for p in prompts]})

    def generate(self, prompt: str, style: str = "cgi_family", size: str = "1:1", seed: int = 0, n: int = 1,
                 references: list[str] | None = None, steps: int = 4, name: str = "image") -> dict:
        w, h = SIZES[size]
        out = self._new(name)
        full = styled(prompt, style)
        res = self._run({"prompts": [full] * n, "width": w, "height": h, "seed": seed, "steps": steps,
                         "references": [str(r) for r in (references or [])], "out_dir": str(out), "name": name})
        meta = {"model": "FLUX.2 [klein] 4B (Apache-2.0)", "prompt": full, "size": [w, h], "seed": seed,
                "steps": steps, "references": references or [], "device": self.info.get("device"), **res}
        (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return meta

    def character_sheet(self, description: str, style: str = "cgi_family", seed: int = 0,
                        angles: tuple[str, ...] = ("front", "three_quarter", "side", "back", "closeup"),
                        size: str = "1:1") -> dict:
        """Front view from text, then every other angle conditioned on the front view as a reference,
        so face, proportions, colours and outfit stay the same."""
        base = f"{description}. Character design on a plain light grey studio background"
        front = self.generate(f"{base}, {ANGLES['front']}", style, size, seed, name="front")
        ref = front["paths"][0]
        views = {"front": ref}
        for a in angles:
            if a == "front":
                continue
            r = self.generate(f"The same character as in the reference image, identical face, colours, proportions "
                              f"and outfit. {base}, {ANGLES[a]}", style, size, seed, references=[ref], name=a)
            views[a] = r["paths"][0]
        sheet = contact_sheet(list(views.values()), list(views.keys()), self._new("sheet") / "sheet.png")
        return {"views": views, "sheet": str(sheet), "seed": seed, "description": description}

    def edit(self, image: str, instruction: str, style: str = "cgi_family", size: str = "1:1", seed: int = 0) -> dict:
        return self.generate(instruction, style, size, seed, references=[image], name="edit")

    def storyboard(self, shots: list[str], style: str = "storyboard", size: str = "draft_16:9", seed: int = 0,
                   references: list[str] | None = None) -> dict:
        paths = [self.generate(s, style, size, seed + i, references=references, name=f"shot{i + 1:02d}")["paths"][0]
                 for i, s in enumerate(shots)]
        board = contact_sheet(paths, [f"{i + 1}. {s[:40]}" for i, s in enumerate(shots)],
                              self._new("storyboard") / "storyboard.png", cols=3)
        return {"shots": paths, "board": str(board)}

    def upscale(self, image: str, factor: int = 2, refine: bool = True, prompt: str = "", seed: int = 0) -> dict:
        """Lanczos upscale, then (refine=True) a reference-guided re-render at the new size to add real detail."""
        im = Image.open(image).convert("RGB")
        w, h = im.size[0] * factor, im.size[1] * factor
        w, h = w - w % 16, h - h % 16
        out = self._new("upscale")
        big = out / "lanczos.png"
        im.resize((w, h), Image.LANCZOS).save(big)
        if not refine:
            return {"paths": [str(big)]}
        res = self._run({"prompts": [f"{prompt}. Exactly the same image as the reference, same composition and "
                                     "colours, higher detail, sharp"], "width": w, "height": h, "seed": seed,
                         "references": [str(big)], "out_dir": str(out), "name": "upscaled"})
        return res


def contact_sheet(paths: list[str], labels: list[str], dst: Path, cols: int | None = None, cell: int = 512) -> Path:
    cols = cols or len(paths)
    rows = (len(paths) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * (cell + 40)), "#FAF4EE")
    d = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
    for i, (p, lab) in enumerate(zip(paths, labels)):
        im = Image.open(p).convert("RGB")
        im.thumbnail((cell, cell))
        x, y = (i % cols) * cell, (i // cols) * (cell + 40)
        sheet.paste(im, (x + (cell - im.width) // 2, y))
        d.text((x + 10, y + cell + 8), lab, fill="#254C40", font=font)
    sheet.save(dst)
    return dst
