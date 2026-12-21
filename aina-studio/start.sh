#!/usr/bin/env bash
# Start AINA AI STUDIO.
#   ./start.sh            this computer only: http://127.0.0.1:7860
#   ./start.sh lan        iPhone on the same Wi-Fi: http://<computer-ip>:7860
#   ./start.sh tailscale  iPhone anywhere, private network (free Tailscale personal plan, your own login)
#   ./start.sh tunnel     iPhone anywhere via a free Cloudflare quick tunnel (temporary public address,
#                         every request still needs your token; the address changes at each start)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
AH="${AINA_HOME:-$HOME/.aina-studio}"
[ -f "$AH/env" ] || { echo "Run ./install.sh first."; exit 1; }
# shellcheck disable=SC1091
source "$AH/env"
MODE="${1:-local}"; PORT="${AINA_PORT:-7860}"; export AINA_PORT="$PORT"
run() { exec "$AINA_APP_PYTHON" -c "from aina_hub.app import serve; serve()"; }
show() { echo; echo "Open on iPhone (Safari):  $1"; echo "Token: $AINA_TOKEN"
         command -v qrencode >/dev/null && qrencode -t ansiutf8 "$1"
         echo "Then Share → Add to Home Screen. Stop with Ctrl+C."; echo; }

case "$MODE" in
  local) export AINA_HOST=127.0.0.1; echo "http://127.0.0.1:$PORT"; run ;;
  lan)
    export AINA_HOST=0.0.0.0
    IP="$( (ipconfig getifaddr en0 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}') | head -1)"
    show "http://$IP:$PORT"; run ;;
  tailscale)
    command -v tailscale >/dev/null || { echo "Install Tailscale (free): https://tailscale.com/download — sign in on this computer and on the iPhone, then re-run."; exit 1; }
    export AINA_HOST=127.0.0.1
    # HTTPS inside your private tailnet only (not on the public internet)
    tailscale serve --bg --https=443 "http://127.0.0.1:$PORT" >/dev/null
    NAME="$(tailscale status --json | "$AINA_APP_PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
    show "https://$NAME"; run ;;
  tunnel)
    command -v cloudflared >/dev/null || { echo "Install cloudflared (free): brew install cloudflared  (Linux: see Cloudflare docs)"; exit 1; }
    export AINA_HOST=127.0.0.1
    LOG="$AH/tunnel.log"; : > "$LOG"; chmod 600 "$LOG"
    cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:$PORT" >"$LOG" 2>&1 &
    TPID=$!; trap 'kill $TPID 2>/dev/null' EXIT
    for _ in $(seq 60); do URL="$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' "$LOG" | head -1 || true)"; [ -n "$URL" ] && break; sleep 1; done
    show "${URL:-see $LOG}"
    "$AINA_APP_PYTHON" -c "from aina_hub.app import serve; serve()" ;;
  *) echo "usage: $0 [local|lan|tailscale|tunnel]"; exit 1 ;;
esac
