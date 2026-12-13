#!/usr/bin/env bash
# Start AINA VOICE STUDIO.
#   ./scripts/run.sh            -> only this computer (http://127.0.0.1:7860)
#   ./scripts/run.sh --lan      -> also iPhone on the same Wi-Fi, protected by a token
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d .venv ] && . .venv/bin/activate
if [ "${1:-}" = "--lan" ]; then
  TOKEN_FILE="${AINA_DATA_DIR:-$HOME/.aina-studio}/token"
  mkdir -p "$(dirname "$TOKEN_FILE")"; chmod 700 "$(dirname "$TOKEN_FILE")"
  [ -f "$TOKEN_FILE" ] || (python3 -c "import secrets;print(secrets.token_urlsafe(24))" > "$TOKEN_FILE"; chmod 600 "$TOKEN_FILE")
  export AINA_TOKEN="$(cat "$TOKEN_FILE")" AINA_HOST=0.0.0.0
  IP=$( (ipconfig getifaddr en0 || hostname -I | awk '{print $1}') 2>/dev/null )
  echo "Open on iPhone: http://${IP}:7860   token: ${AINA_TOKEN}"
fi
exec python -m aina_voice.cli serve
