#!/usr/bin/env bash
# Live stack on this Mac: agent worker API (Codex/Ollama) + Cloudflare tunnel + keep-awake.
# Usage: scripts/live.sh           (prints the public tunnel URL and the worker token)
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${WORKER_PORT:-8787}"
LOG_DIR="data/live"; mkdir -p "$LOG_DIR"

# Codex CLI lives under nvm; make sure the worker can find it.
export PATH="$(ls -d "$HOME"/.nvm/versions/node/*/bin 2>/dev/null | tail -1):$PATH"

./.venv/bin/python -c "from gc_agent.server import worker_token; worker_token()"  # create token once
TOKEN="$(cat data/worker_token)"

cleanup() { kill ${WORKER_PID:-} ${TUNNEL_PID:-} ${AWAKE_PID:-} 2>/dev/null || true; }
trap cleanup EXIT INT TERM

caffeinate -dimsu & AWAKE_PID=$!

./.venv/bin/python -m uvicorn gc_agent.server:app --host 127.0.0.1 --port "$PORT" \
  >"$LOG_DIR/worker.log" 2>&1 & WORKER_PID=$!

for _ in $(seq 1 30); do curl -sf "http://127.0.0.1:$PORT/health" >/dev/null && break; sleep 1; done
curl -sf "http://127.0.0.1:$PORT/health" >/dev/null || { echo "worker failed to start, see $LOG_DIR/worker.log"; exit 1; }

cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:$PORT" >"$LOG_DIR/tunnel.log" 2>&1 & TUNNEL_PID=$!
URL=""
for _ in $(seq 1 40); do
  URL="$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOG_DIR/tunnel.log" | head -1 || true)"
  [ -n "$URL" ] && break; sleep 1
done
[ -n "$URL" ] || { echo "tunnel failed, see $LOG_DIR/tunnel.log"; exit 1; }
echo "$URL" > "$LOG_DIR/tunnel_url"

echo "============================================================"
echo " Worker   : http://127.0.0.1:$PORT  (log: $LOG_DIR/worker.log)"
echo " Tunnel   : $URL"
echo " Vercel env -> WORKER_URL=$URL"
echo "              WORKER_TOKEN=(cat data/worker_token)"
echo " Check    : curl $URL/health"
echo "============================================================"
wait $WORKER_PID
