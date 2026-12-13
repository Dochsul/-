"""Visual production for an episode: character references -> scene keyframes -> animated shots.

1. character_refs: one front-view reference per character (Image Studio, FLUX.2 klein 4B), saved into the
   bible (reference_images), reused by every episode so characters stay the same.
2. keyframes: one keyframe per scene from the bible's scene prompt, conditioned on the characters'
   references (multi-reference editing keeps faces, colours and outfits).
3. shots: real neural video (Video Studio, FastWan2.2-TI2V-5B). Shot 1 of a scene starts from the scene
   keyframe; every following shot starts from the previous shot's last frame, so the scene is continuous.
   Prompts are encoded once (text encoder) and rendered afterwards (transformer), which keeps peak RAM
   within 16 GB.
Files: <visuals_dir>/<scene>.png and <visuals_dir>/<scene>_<k>.mp4; animatic.render uses the clips.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from .bible import Episode, Series, character_prompt, scene_prompt

SHOT_SECONDS = 3.0


def character_refs(series: Series, images, out_dir: Path, seed: int = 0) -> dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    refs = {}
    for c in series.characters:
        if c.reference_images and Path(c.reference_images[0]).exists():
            refs[c.id] = c.reference_images[0]
            continue
        prompt = (f"{series.style.render}. {series.style.lighting}. Original character design: "
                  f"{character_prompt(series, c.id)} Full body, front view, friendly expression, "
                  "plain light background. Avoid: " + series.style.negative)
        r = images.generate(prompt, style="cgi_family", size="1:1", seed=c.seed or seed, name=f"ref-{c.id}")
        dst = out_dir / f"ref_{c.id}.png"
        shutil.copy(r["paths"][0], dst)
        c.reference_images = [str(dst)]
        refs[c.id] = str(dst)
    return refs


def keyframes(series: Series, ep: Episode, images, visuals_dir: Path, size: str = "16:9") -> dict[str, str]:
    visuals_dir.mkdir(parents=True, exist_ok=True)
    out = {}
    for sc in ep.scenes:
        dst = visuals_dir / f"{sc.id}.png"
        if dst.exists():
            out[sc.id] = str(dst)
            continue
        sp = scene_prompt(series, sc)
        refs = [p for p in sp["reference_images"] if Path(p).exists()][:4]
        prompt = (f"{sp['prompt']} Keep every character exactly as in the reference images (same face, colours, "
                  f"proportions and outfit). Avoid: {sp['negative']}")
        r = images.generate(prompt, style="cgi_family", size=size, seed=sp["seed"], references=refs or None,
                            name=f"key-{sc.id}")
        shutil.copy(r["paths"][0], dst)
        out[sc.id] = str(dst)
    return out


def shot_prompts(series: Series, ep: Episode) -> list[dict]:
    """One entry per shot: the scene action split over its shots, plus style and safety terms."""
    shots = []
    for sc in ep.scenes:
        n = max(1, sc.shots)
        beats = [b.strip() for b in sc.action.replace(";", ".").split(".") if b.strip()] or [sc.action]
        for k in range(n):
            beat = beats[min(k * len(beats) // n, len(beats) - 1)]
            who = ", ".join(series.character(c).kind for c in sc.characters)
            shots.append({"scene": sc.id, "k": k + 1,
                          "prompt": (f"{beat}. Characters: {who}. Setting: {sc.setting}. Camera: {sc.camera}. "
                                     f"{series.style.render}, {series.style.lighting}, smooth natural motion, "
                                     "expressive faces, consistent characters")})
    return shots


def encode_shots(series: Series, ep: Episode, video, visuals_dir: Path) -> Path:
    visuals_dir.mkdir(parents=True, exist_ok=True)
    shots = shot_prompts(series, ep)
    (visuals_dir / "shots.json").write_text(json.dumps(shots, ensure_ascii=False, indent=2), encoding="utf-8")
    return video.encode([s["prompt"] for s in shots], visuals_dir / "shots_embeds.pt")


def render_shots(series: Series, ep: Episode, video, visuals_dir: Path, size: str = "16:9_draft",
                 seconds: float = SHOT_SECONDS, only: list[str] | None = None) -> list[dict]:
    shots = json.loads((visuals_dir / "shots.json").read_text(encoding="utf-8"))
    embeds = visuals_dir / "shots_embeds.pt"
    done = []
    prev_scene, prev_clip = None, None
    for i, s in enumerate(shots):
        dst = visuals_dir / f"{s['scene']}_{s['k']}.mp4"
        if only and s["scene"] not in only:
            continue
        if dst.exists():
            prev_scene, prev_clip = s["scene"], dst
            continue
        sc = next(x for x in ep.scenes if x.id == s["scene"])
        seed = (sum(series.character(c).seed for c in sc.characters) or 1) + 101 * s["k"]
        if s["scene"] == prev_scene and prev_clip is not None:
            meta = video.extend(str(prev_clip), embeds=str(embeds), index=i, size=size, seconds=seconds, seed=seed)
        else:
            meta = video.generate(image=str(visuals_dir / f"{s['scene']}.png"), embeds=str(embeds), index=i,
                                  size=size, seconds=seconds, seed=seed, name=f"{s['scene']}_{s['k']}")
        shutil.copy(meta["file"], dst)
        done.append({**s, "file": str(dst), "generation_seconds": meta["generation_seconds"]})
        prev_scene, prev_clip = s["scene"], dst
    return done


def scene_clips(visuals_dir: Path | None, scene_id: str) -> list[Path]:
    if not visuals_dir:
        return []
    return sorted(visuals_dir.glob(f"{scene_id}_*.mp4"), key=lambda p: int(p.stem.rsplit("_", 1)[1]))
