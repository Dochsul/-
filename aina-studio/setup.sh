#!/usr/bin/env bash
# Воспроизводимая установка AINA Studio (Ubuntu 24.04, без GPU). Идемпотентно.
set -euo pipefail
cd "$(dirname "$0")"
if command -v apt-get >/dev/null; then
  SUDO=$([ "$(id -u)" = 0 ] && echo "" || echo sudo)
  $SUDO apt-get update -qq || true
  $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ffmpeg libegl1 libegl-mesa0 libgl1-mesa-dri libgbm1 fonts-noto-core >/dev/null
fi
export VIRTUAL_ENV="${AINA_VENV:-/opt/aina-venv}"
models_dir="${AINA_MODELS:-/opt/aina-models}"
[ -x "$VIRTUAL_ENV/bin/python" ] || uv venv -q -p 3.13 "$VIRTUAL_ENV"
uv pip install -q -r requirements.txt
mkdir -p "$models_dir"
"$VIRTUAL_ENV/bin/python" -m piper.download_voices --data-dir "$models_dir" ru_RU-irina-medium
(cd remotion && npm ci --no-audit --no-fund --silent)
# Официальные Remotion Agent Skills (не вендорим: в репозитории нет файла лицензии)
if [ ! -d ../.claude/skills/remotion-best-practices ]; then
  tmp=$(mktemp -d)
  git clone -q --depth 1 https://github.com/remotion-dev/skills "$tmp/s"
  mkdir -p ../.claude/skills
  cp -r "$tmp/s/skills/remotion-best-practices" ../.claude/skills/
fi
echo "AINA Studio готова."
