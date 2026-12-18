#!/usr/bin/env bash
# AINA VOICE STUDIO installer (macOS / Linux). Usage: ./scripts/install.sh [chatterbox|qwen3|none]
# Chatterbox and Qwen3-TTS pin incompatible transformers versions, so each gets its own
# environment: .venv (chatterbox, default) or .venv-qwen3. Profiles and history are shared.
# Installs only free, open-source software. Nothing is bought, no account is created.
set -euo pipefail
cd "$(dirname "$0")/.."
ENGINE="${1:-chatterbox}"

if ! command -v ffmpeg >/dev/null || ! command -v sox >/dev/null; then
  if command -v brew >/dev/null; then brew install ffmpeg espeak-ng sox
  elif command -v apt-get >/dev/null; then sudo apt-get install -y ffmpeg espeak-ng sox
  else echo "Install FFmpeg manually, then re-run."; exit 1; fi
fi

VENV=.venv; [ "$ENGINE" = "qwen3" ] && VENV=.venv-qwen3
python3 -m venv "$VENV"
. "$VENV/bin/activate"
pip install -U pip
case "$ENGINE" in
  chatterbox) pip install -e ".[dev,chatterbox]" ;;
  qwen3)      pip install -e ".[dev,qwen3]" ;;
  none)       pip install -e ".[dev]" ;;
  *) echo "unknown engine $ENGINE"; exit 1 ;;
esac

python -m aina_voice.cli hardware
python -m aina_voice.cli engines
echo
echo "Done. Start with: ./scripts/run.sh $ENGINE   then open http://127.0.0.1:7860"
echo "Model weights download from huggingface.co on the first generation (2-5 GB)."
