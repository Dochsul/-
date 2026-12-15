"""Lip-sync worker: MuseTalk 1.5 (MIT) on CPU or GPU, MediaPipe Face Landmarker (Apache-2.0) for face boxes and
masks instead of MuseTalk's mmpose/DWPose + BiSeNet preprocessing (heavy, not needed for inference).

Run in the ML environment:  python worker.py '<json job>'
Job: {"video": path (mp4 or still image), "audio": wav/mp3, "out": mp4, "fps": 25, "batch": 8}
Env: AINA_MUSETALK_ROOT (git checkout, MIT), AINA_MUSETALK_MODELS (folder with musetalkV15/, sd-vae/, whisper/,
face_landmarker.task). Prints one JSON line with timings.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

# MediaPipe 478-point mesh indices
FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176,
             149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
NOSE_MID = 5        # lower nose bridge (DWPose/68-point index 29 equivalent)
CHIN = 152


def crop_box(pts: np.ndarray, w: int, h: int, extra_margin: int = 10) -> tuple[int, int, int, int]:
    """MuseTalk's box rule on mesh points: x from the face oval, top mirrored around the nose bridge, bottom = chin."""
    oval = pts[FACE_OVAL]
    x1, x2 = int(oval[:, 0].min()), int(oval[:, 0].max())
    y_bottom = int(oval[:, 1].max())
    half = y_bottom - pts[NOSE_MID, 1]
    y1 = int(max(0, pts[NOSE_MID, 1] - half))
    y2 = int(min(h, y_bottom + extra_margin))
    return max(0, x1), y1, min(w, x2), y2


def smooth_boxes(boxes: list[tuple], k: int = 5) -> list[tuple[int, int, int, int]]:
    """Moving average over time so the pasted mouth region does not jitter."""
    a = np.array(boxes, dtype=np.float32)
    out = np.empty_like(a)
    for i in range(len(a)):
        lo, hi = max(0, i - k // 2), min(len(a), i + k // 2 + 1)
        out[i] = a[lo:hi].mean(0)
    return [tuple(int(round(v)) for v in b) for b in out]


def lower_face_mask(pts: np.ndarray, shape: tuple[int, int], blur_frac: float = 0.06) -> np.ndarray:
    """Soft mask of the face oval below the nose: where the generated mouth/jaw replaces the original."""
    import cv2
    h, w = shape
    m = np.zeros((h, w), np.uint8)
    cv2.fillPoly(m, [pts[FACE_OVAL].astype(np.int32)], 255)
    top = int(pts[NOSE_MID, 1] + 0.1 * (pts[CHIN, 1] - pts[NOSE_MID, 1]))  # just under the nose tip
    m[:top] = 0
    k = max(3, int(blur_frac * (pts[CHIN, 1] - pts[NOSE_MID, 1]) * 4) | 1)
    return cv2.GaussianBlur(m, (k, k), 0).astype(np.float32) / 255.0


def _frames(src: str, fps: int, tmp: Path) -> list[np.ndarray]:
    import cv2
    if Path(src).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
        return [cv2.imread(src)]
    subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-vf", f"fps={fps}", str(tmp / "%06d.png")], check=True)
    return [cv2.imread(str(p)) for p in sorted(tmp.glob("*.png"))]


def run(job: dict) -> dict:
    import cv2
    import torch
    root = Path(os.environ["AINA_MUSETALK_ROOT"])
    models = Path(os.environ["AINA_MUSETALK_MODELS"])
    sys.path.insert(0, str(root))
    from mediapipe.tasks.python import BaseOptions, vision
    import mediapipe as mp
    from transformers import WhisperModel
    from musetalk.models.unet import PositionalEncoding, UNet
    from musetalk.models.vae import VAE
    from musetalk.utils.audio_processor import AudioProcessor

    t0 = time.time()
    fps = int(job.get("fps", 25))
    device = "cuda" if torch.cuda.is_available() else "cpu"
    torch.set_num_threads(int(os.environ.get("OMP_NUM_THREADS", os.cpu_count() or 4)))
    with tempfile.TemporaryDirectory() as td:
        frames = _frames(job["video"], fps, Path(td))
    h, w = frames[0].shape[:2]

    lm = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(models / "face_landmarker.task")), num_faces=1))
    pts_list = []
    for f in frames:
        r = lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(f, cv2.COLOR_BGR2RGB)))
        if not r.face_landmarks:
            pts_list.append(None)
            continue
        pts_list.append(np.array([[p.x * w, p.y * h] for p in r.face_landmarks[0]], np.float32))
    found = [p for p in pts_list if p is not None]
    if not found:
        raise RuntimeError("no face found in the source (MediaPipe works on human-like faces)")
    pts_list = [p if p is not None else found[0] for p in pts_list]
    boxes = smooth_boxes([crop_box(p, w, h) for p in pts_list])
    t_detect = time.time() - t0

    vae = VAE(model_path=str(models / "sd-vae"))
    unet = UNet(unet_config=str(models / "musetalkV15" / "musetalk.json"),
                model_path=str(models / "musetalkV15" / "unet.pth"), device=device)
    pe = PositionalEncoding(d_model=384).to(device)
    vae.vae.to(device)
    unet.model.to(device)
    ap = AudioProcessor(feature_extractor_path=str(models / "whisper"))
    whisper = WhisperModel.from_pretrained(str(models / "whisper")).to(device).eval()
    feats, n = ap.get_audio_feature(job["audio"])
    chunks = ap.get_whisper_chunk(feats, device, unet.model.dtype, whisper, n, fps=fps,
                                  audio_padding_length_left=2, audio_padding_length_right=2)

    latents = []
    for f, (x1, y1, x2, y2) in zip(frames, boxes):
        crop = cv2.resize(f[y1:y2, x1:x2], (256, 256), interpolation=cv2.INTER_LANCZOS4)
        latents.append(vae.get_latents_for_unet(crop))
    # play the source forward and backward so any audio length loops without a jump
    cyc = list(range(len(frames))) + list(range(len(frames) - 1, -1, -1)) if len(frames) > 1 else [0]
    t_prep = time.time() - t0

    out_dir = Path(tempfile.mkdtemp())
    batch = int(job.get("batch", 8))
    timesteps = torch.tensor([0], device=device)
    k = 0
    with torch.no_grad():
        for b in range(0, len(chunks), batch):
            idx = [cyc[(b + j) % len(cyc)] for j in range(min(batch, len(chunks) - b))]
            audio = pe(torch.stack([chunks[b + j] for j in range(len(idx))]).to(device))
            lat = torch.cat([latents[i] for i in idx], 0).to(device, unet.model.dtype)
            pred = unet.model(lat, timesteps, encoder_hidden_states=audio).sample
            for i, face in zip(idx, vae.decode_latents(pred)):
                x1, y1, x2, y2 = boxes[i]
                frame = frames[i].copy()
                patch = cv2.resize(face.astype(np.uint8), (x2 - x1, y2 - y1))
                m = lower_face_mask(pts_list[i], (h, w))[y1:y2, x1:x2, None]
                frame[y1:y2, x1:x2] = (patch * m + frame[y1:y2, x1:x2] * (1 - m)).astype(np.uint8)
                cv2.imwrite(str(out_dir / f"{k:06d}.png"), frame)
                k += 1
    t_gen = time.time() - t0
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(fps), "-i", str(out_dir / "%06d.png"),
                    "-i", job["audio"], "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-crf", "17",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                    job["out"]], check=True)
    for p in out_dir.glob("*.png"):
        p.unlink()
    out_dir.rmdir()
    import resource
    return {"ok": True, "file": job["out"], "frames": k, "fps": fps, "size": [w, h], "device": device,
            "model": "MuseTalk 1.5 (MIT) + MediaPipe Face Landmarker (Apache-2.0)",
            "detect_s": round(t_detect, 1), "prepare_s": round(t_prep, 1), "total_s": round(time.time() - t0, 1),
            "generate_s": round(t_gen - t_prep, 1),
            "peak_rss_gb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 2)}


if __name__ == "__main__":
    try:
        print(json.dumps(run(json.loads(sys.argv[1]))))
    except Exception as e:  # report, do not hang the caller
        print(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}))
        sys.exit(1)
