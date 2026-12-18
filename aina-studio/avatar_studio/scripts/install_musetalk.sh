#!/usr/bin/env bash
# Installs MuseTalk 1.5 (code MIT, weights MIT; VAE sd-vae-ft-mse MIT; whisper-tiny MIT) and the
# MediaPipe face landmarker (Apache-2.0) for AINA Avatar Studio. ~4 GB.
# Needs the ML Python (torch, diffusers, transformers) plus: pip install mediapipe omegaconf librosa
# Linux: MediaPipe needs libEGL even without a GPU: sudo apt-get install -y libegl1 libgles2
# Hardware: GPU -> real time; CPU (4 cores) -> roughly 1-2 s per video frame at 25 fps.
set -euo pipefail
HOME_DIR="${AINA_AVATAR_HOME:-$HOME/.aina-studio/engines/musetalk}"
PY="${AINA_ML_PYTHON:-python3}"
mkdir -p "$HOME_DIR/models"
[ -d "$HOME_DIR/MuseTalk" ] || git clone --depth 1 https://github.com/TMElyralab/MuseTalk.git "$HOME_DIR/MuseTalk"
export HF_HUB_DISABLE_XET=1
"$PY" - "$HOME_DIR/models" <<'PY'
import sys
from huggingface_hub import snapshot_download
d = sys.argv[1]
snapshot_download("TMElyralab/MuseTalk", local_dir=d, allow_patterns=["musetalkV15/*"])
snapshot_download("stabilityai/sd-vae-ft-mse", local_dir=d + "/sd-vae", allow_patterns=["config.json", "diffusion_pytorch_model.bin"])
snapshot_download("openai/whisper-tiny", local_dir=d + "/whisper", allow_patterns=["config.json", "pytorch_model.bin", "preprocessor_config.json"])
PY
curl -sSL -o "$HOME_DIR/models/face_landmarker.task" \
  https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task
echo "MuseTalk ready in $HOME_DIR"
