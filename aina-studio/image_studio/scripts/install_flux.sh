#!/usr/bin/env bash
# Downloads FLUX.2 [klein] 4B (Apache-2.0, ungated) for AINA Image Studio, ~15 GB (diffusers folders only; the duplicate single-file checkpoint is skipped).
# NOT the 9B variant: its licence is non-commercial.
# Needs a Python with diffusers >= 0.39, torch, transformers (AINA_ML_PYTHON).
# Hardware: GPU 12-16 GB -> seconds per image; CPU (16 GB RAM, AVX512-BF16) -> ~2.5 min per 1024px image.
set -euo pipefail
DEST="${AINA_FLUX2_DIR:-$HOME/.aina-studio/engines/flux2-klein-4b}"
PY="${AINA_ML_PYTHON:-python3}"
mkdir -p "$DEST"
export HF_HUB_DISABLE_XET=1
for attempt in 1 2 3 4; do
  if "$PY" -c "import sys; from huggingface_hub import snapshot_download; snapshot_download('black-forest-labs/FLUX.2-klein-4B', local_dir=sys.argv[1], allow_patterns=['model_index.json','scheduler/*','text_encoder/*','tokenizer/*','transformer/*','vae/*'])" "$DEST"
  then echo "FLUX.2 klein 4B ready in $DEST"; exit 0; fi
  echo "download interrupted, retry $attempt"; sleep $((attempt * 10))
done
exit 1
