#!/usr/bin/env bash
# Монтаж: assemble.sh <папка проекта>  (нужны build/frames, build/voice.wav, build/timing.json)
set -euo pipefail
PRJ=$(realpath "$1")
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PUB="$PRJ/build/public"
mkdir -p "$PUB" "$PRJ/build/out"
ln -sfn "$PRJ/build/frames" "$PUB/frames"
cp "$PRJ/build/voice.wav" "$PUB/voice.wav"
python3 - "$PRJ" <<'PY'
import json, sys, glob
p = sys.argv[1]
t = json.load(open(p + '/build/timing.json'))
n = len(glob.glob(p + '/build/frames/?????.png'))
need = round(t['duration'] * 30)
assert n >= need, f'кадров {n} из {need}: рендер не закончен'
import os
if os.path.exists(p + '/build/words.json'):
    words = json.load(open(p + '/build/words.json'))
    for s in t['segments']:
        k = len(s.get('subtitle', s['text']).split(' '))
        s['words'], words = words[:k], words[k:]
json.dump({**t, 'frameCount': n, 'disclaimer': 'Образовательная 3D-схема. Процесс ускорен. Не является медицинской консультацией.'},
          open(p + '/build/props.json', 'w'), ensure_ascii=False)
PY
# есть overlay.json: стиль «одно слово + карточки» вместо субтитров
COMP=aina
if [ -f "$PRJ/overlay.json" ]; then COMP=words; python3 "$ROOT/scripts/overlay_props.py" "$PRJ"; fi
BROWSER=${REMOTION_BROWSER:-$(ls /opt/pw-browsers/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell 2>/dev/null | head -1 || true)}
cd "$ROOT/remotion"
npx remotion render src/index.tsx "$COMP" "$PRJ/build/out/raw.mp4" --props="$PRJ/build/props.json" --public-dir="$PUB" \
  --codec=h264 --crf=18 --log=error ${BROWSER:+--browser-executable="$BROWSER"}
ffmpeg -y -v error -i "$PRJ/build/out/raw.mp4" -c:v copy -af loudnorm=I=-14:TP=-1.5:LRA=11 -ar 48000 -c:a aac -b:a 192k \
  -movflags +faststart "$PRJ/build/out/final.mp4"
ffprobe -v error -show_entries stream=codec_name,width,height,r_frame_rate:format=duration -of compact "$PRJ/build/out/final.mp4"
