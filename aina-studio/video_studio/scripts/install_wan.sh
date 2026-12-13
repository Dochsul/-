#!/usr/bin/env bash
# Downloads FastWan2.2-TI2V-5B (Apache-2.0) for AINA Video Studio. ~24 GB on disk:
# text encoder UMT5-XXL 11.4 GB, transformer 10 GB, VAE 2.8 GB.
# Uses the same ML virtualenv as Image Studio (diffusers >= 0.39, torch, transformers).
# Hardware: NVIDIA GPU with 24 GB (RTX 3090/4090) for 720p in ~1 min; 16 GB with CPU offload;
# CPU-only works at preview sizes (minutes per second of video).
set -euo pipefail
DEST="${AINA_WAN_DIR:-$HOME/.aina-studio/engines/wan/FastWan2.2-TI2V-5B}"
PY="${AINA_ML_PYTHON:-python3}"
mkdir -p "$DEST"
export HF_HUB_DISABLE_XET=1
for attempt in 1 2 3 4; do
  if "$PY" - "$DEST" <<'PY'
import sys
from huggingface_hub import snapshot_download
snapshot_download("FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers", local_dir=sys.argv[1],
                  allow_patterns=["model_index.json", "scheduler/*", "text_encoder/*", "tokenizer/*",
                                  "transformer/*", "vae/*"])
PY
  then echo "Wan ready in $DEST"; exit 0; fi
  echo "download interrupted, retry $attempt"; sleep $((attempt * 10))
done
exit 1
