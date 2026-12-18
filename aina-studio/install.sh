#!/usr/bin/env bash
# AINA AI STUDIO — one-command installer for your own Mac (Apple Silicon / Intel) or Linux PC.
#
#   ./install.sh                 # the app + voice (Qwen3-TTS clone); ~6 GB
#   ./install.sh all             # + music, images, video, avatar models; ~65 GB disk
#   ./install.sh voice,music     # any comma list of: voice music image video avatar
#
# Only free, open-source software and openly licensed model weights (MIT / Apache-2.0) are installed.
# Nothing is bought, no account is created, no key is needed. Weights come from huggingface.co once.
# Everything lives in ~/.aina-studio (change with AINA_HOME). Re-running is safe: finished steps are skipped.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
AH="${AINA_HOME:-$HOME/.aina-studio}"
WANT="${1:-voice}"; [ "$WANT" = "all" ] && WANT="voice,music,image,video,avatar"
has() { [[ ",$WANT," == *",$1,"* ]]; }
say() { printf '\n\033[1;32m== %s\033[0m\n' "$*"; }
mkdir -p "$AH/engines"; chmod 700 "$AH"

say "System tools (FFmpeg, SoX, eSpeak NG, git)"
need=(); for c in ffmpeg sox espeak-ng git curl; do command -v "$c" >/dev/null || need+=("$c"); done
if [ ${#need[@]} -gt 0 ]; then
  if command -v brew >/dev/null; then brew install ffmpeg sox espeak-ng git
  elif command -v apt-get >/dev/null; then sudo apt-get update && sudo apt-get install -y ffmpeg sox espeak-ng git curl fonts-dejavu-core libegl1 libgles2
  else echo "Install manually: ${need[*]} (on Mac first install Homebrew: https://brew.sh)"; exit 1; fi
fi
if [ "$(uname)" = Linux ] && has avatar && ! ldconfig -p 2>/dev/null | grep -q libEGL.so.1; then
  sudo apt-get install -y libegl1 libgles2   # MediaPipe (avatar face tracking) needs libEGL even without a GPU
fi
command -v uv >/dev/null || [ -x "$HOME/.local/bin/uv" ] || curl -LsSf https://astral.sh/uv/install.sh | sh
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
"$UV" python install 3.12

say "AINA app (hub + all studios) in $AH/app"
[ -x "$AH/app/bin/python" ] || "$UV" venv -p 3.12 "$AH/app"
APP="$AH/app/bin/python"
pkgs=(); for d in voice_studio music_studio image_studio video_studio avatar_studio kids_studio cinematic_studio \
                  director_studio trend_studio hub; do pkgs+=(-e "$ROOT/$d"); done
"$UV" pip install --python "$APP" "${pkgs[@]}"
has voice && "$UV" pip install --python "$APP" -e "$ROOT/voice_studio[qwen3]"

ML="$AH/engines/ace-step/venv/bin/python"   # one ML environment (torch + diffusers) serves music, image, video, avatar
if has music || has image || has video || has avatar; then
  say "ML environment + ACE-Step 1.5 (music)"
  AINA_ACE_HOME="$AH/engines/ace-step" bash "$ROOT/music_studio/scripts/install_ace.sh"
  "$UV" pip install --python "$ML" "diffusers>=0.39"
fi
if has image; then say "FLUX.2 klein 4B (images)"
  AINA_ML_PYTHON="$ML" AINA_FLUX2_DIR="$AH/engines/flux2-klein-4b" bash "$ROOT/image_studio/scripts/install_flux.sh"; fi
if has video; then say "FastWan2.2-TI2V-5B (video)"
  AINA_ML_PYTHON="$ML" AINA_WAN_DIR="$AH/engines/wan/FastWan2.2-TI2V-5B" bash "$ROOT/video_studio/scripts/install_wan.sh"; fi
AV="$AH/engines/musetalk/venv/bin/python"
if has avatar; then say "MuseTalk 1.5 (avatar lip-sync)"
  # MediaPipe pins its own numpy/protobuf, so it gets a small venv that also sees the ML packages (.pth link)
  [ -x "$AV" ] || "$UV" venv -p 3.12 "$AH/engines/musetalk/venv"
  "$UV" pip install --python "$AV" "mediapipe>=0.10.20" omegaconf librosa opencv-python-headless
  "$AV" -c "import site; print(site.getsitepackages()[0])" | { read -r d
    "$ML" -c "import site; print(site.getsitepackages()[0])" > "$d/zz_aina_ml.pth"; }
  AINA_ML_PYTHON="$ML" AINA_AVATAR_HOME="$AH/engines/musetalk" bash "$ROOT/avatar_studio/scripts/install_musetalk.sh"; fi

say "Private settings in $AH/env"
ENV="$AH/env"
if [ ! -f "$ENV" ]; then
  TOKEN="$("$APP" -c 'import secrets; print(secrets.token_urlsafe(24))')"
  umask 077
  cat > "$ENV" <<EOF
# AINA AI STUDIO settings. PRIVATE: the token opens your studio. Do not share this file.
export AINA_TOKEN="$TOKEN"
export AINA_DATA_DIR="$AH"
export AINA_TTS_ENGINE=qwen3
export AINA_ML_PYTHON="$ML" AINA_ACE_PYTHON="$ML"
export AINA_ACE_HOME="$AH/engines/ace-step" AINA_ACE_LM=1 AINA_ACE_BF16=1
export AINA_FLUX2_DIR="$AH/engines/flux2-klein-4b"
export AINA_WAN_DIR="$AH/engines/wan/FastWan2.2-TI2V-5B"
export AINA_AVATAR_PYTHON="$AV" AINA_AVATAR_HOME="$AH/engines/musetalk"
export AINA_APP_PYTHON="$APP"
EOF
fi
chmod 600 "$ENV"
"$APP" -m aina_voice.cli hardware || true
echo
echo "Installed. Start the studio with:  $ROOT/start.sh          (this computer only)"
echo "                         iPhone:   $ROOT/start.sh tailscale (private, recommended) — see docs/07-iphone-access.md"
echo "Your access token is in $ENV (AINA_TOKEN)."
