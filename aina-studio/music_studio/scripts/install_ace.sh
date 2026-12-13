#!/usr/bin/env bash
# Installs ACE-Step 1.5 (MIT, code + weights) for AINA Music Studio into ~/.aina-studio/engines/ace-step
# Needs ~10 GB disk; RAM: 16 GB for CPU generation (slow, ~3 s per second of music), or an NVIDIA GPU >= 6 GB.
set -euo pipefail
HOME_DIR="${AINA_ACE_HOME:-$HOME/.aina-studio/engines/ace-step}"
COMMIT="ca1e85fe9430179831e6bc6be790c332190a3866"
mkdir -p "$HOME_DIR"
command -v uv >/dev/null || python3 -m pip install --user uv
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
if [ ! -d "$HOME_DIR/ACE-Step-1.5" ]; then
  git clone https://github.com/ace-step/ACE-Step-1.5.git "$HOME_DIR/ACE-Step-1.5"
fi
git -C "$HOME_DIR/ACE-Step-1.5" fetch -q --depth 1 origin "$COMMIT" || true
git -C "$HOME_DIR/ACE-Step-1.5" checkout -q "$COMMIT" || echo "using current checkout"
"$UV" python install 3.12
[ -x "$HOME_DIR/venv/bin/python" ] || "$UV" venv -p 3.12 "$HOME_DIR/venv"
"$UV" pip install --python "$HOME_DIR/venv/bin/python" "torch==2.10.0" "torchaudio==2.10.0" "torchvision==0.25.0" \
  "transformers>=4.51,<4.58" "diffusers>=0.37" scipy soundfile loguru einops "accelerate>=1.12" numba \
  vector-quantize-pytorch toml modelscope peft pytorch-wavelets pywavelets "setuptools<72" diskcache \
  matplotlib python-dotenv huggingface_hub librosa typer-slim
"$UV" pip install --python "$HOME_DIR/venv/bin/python" --no-deps -e "$HOME_DIR/ACE-Step-1.5"
HF_HUB_DISABLE_XET=1 "$HOME_DIR/venv/bin/python" - <<PY
from huggingface_hub import snapshot_download
for i in range(4):
    try:
        snapshot_download("ACE-Music/Ace-Step1.5", local_dir="$HOME_DIR/checkpoints"); break
    except Exception as e:
        print("retry", i, e)
PY
echo "ACE-Step ready in $HOME_DIR"
