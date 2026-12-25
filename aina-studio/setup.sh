#!/usr/bin/env bash
# Воспроизводимая установка AINA Studio (Ubuntu 24.04, без GPU). Идемпотентно.
set -euo pipefail
cd "$(dirname "$0")"
if command -v apt-get >/dev/null; then
  SUDO=$([ "$(id -u)" = 0 ] && echo "" || echo sudo)
  $SUDO apt-get update -qq || true
  $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ffmpeg libegl1 libegl-mesa0 libgl1-mesa-dri libgbm1 fonts-noto-core unzip >/dev/null
fi
models_dir="${AINA_MODELS:-/opt/aina-models}"
assets_dir="${AINA_ASSETS:-/opt/aina-assets}"

# три отдельных окружения: зависимости Blender, Qwen3-TTS и WhisperX несовместимы
venv() {  # venv <путь> <python> <requirements>
  [ -x "$1/bin/python" ] || uv venv -q -p "$2" "$1"
  VIRTUAL_ENV="$1" uv pip install -q -r "$3"
}
venv /opt/aina-venv 3.13 requirements.txt
venv /opt/aina-tts 3.12 requirements-tts.txt
venv /opt/aina-align 3.12 requirements-align.txt

mkdir -p "$models_dir/nltk_data/tokenizers" "$assets_dir"
/opt/aina-venv/bin/python -m piper.download_voices --data-dir "$models_dir" ru_RU-irina-medium
# токенизатор для WhisperX (сам NLTK отказывается качать через прокси)
if [ ! -d "$models_dir/nltk_data/tokenizers/punkt_tab" ]; then
  curl -sSf -o "$models_dir/nltk_data/tokenizers/punkt_tab.zip" \
    https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/tokenizers/punkt_tab.zip
  unzip -q -o "$models_dir/nltk_data/tokenizers/punkt_tab.zip" -d "$models_dir/nltk_data/tokenizers"
fi
# Анатомические модели Z-Anatomy (CC BY-SA 4.0), проверенный коммит
if [ ! -f "$assets_dir/z-anatomy/Z-Anatomy/Startup.blend" ]; then
  tmp=$(mktemp -d)
  git clone -q https://github.com/Z-Anatomy/models-of-human-anatomy "$tmp/z"
  git -C "$tmp/z" checkout -q 4a317a3b751835be3f4dcbc5550d3b7cd2cb8e97
  unzip -q -o "$tmp/z/Z-Anatomy.zip" -d "$assets_dir/z-anatomy"
fi
(cd remotion && npm ci --no-audit --no-fund --silent)
# Официальные Remotion Agent Skills (не вендорим: в репозитории нет файла лицензии)
if [ ! -d ../.claude/skills/remotion-best-practices ]; then
  tmp=$(mktemp -d)
  git clone -q --depth 1 https://github.com/remotion-dev/skills "$tmp/s"
  mkdir -p ../.claude/skills
  cp -r "$tmp/s/skills/remotion-best-practices" ../.claude/skills/
fi
echo "AINA Studio готова."
