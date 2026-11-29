#!/usr/bin/env bash
# One-time Vercel setup for the dashboard (web/). Run after `vercel login`.
# Links web/ to a Vercel project, stores WORKER_TOKEN and DASHBOARD_ADMIN_PASSWORD on production,
# then hands over to the live supervisor, which keeps WORKER_URL in sync and redeploys by itself.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/web"

vercel whoami >/dev/null 2>&1 || { echo "Önce giriş yap:  vercel login"; exit 1; }
[ -f .vercel/project.json ] || vercel link --yes

set_env() {  # name value
  vercel env rm "$1" production --yes >/dev/null 2>&1 || true
  printf '%s' "$2" | vercel env add "$1" production >/dev/null
  echo "  $1 ayarlandı"
}

set_env WORKER_TOKEN "$(cat "$ROOT/data/worker_token")"
if [ -z "${DASHBOARD_ADMIN_PASSWORD:-}" ]; then
  read -r -s -p "Panel yönetici şifresi (satış başlatmak için): " DASHBOARD_ADMIN_PASSWORD; echo
fi
set_env DASHBOARD_ADMIN_PASSWORD "$DASHBOARD_ADMIN_PASSWORD"

# The supervisor pushes WORKER_URL and deploys production on its next check (within ~15 s).
# Removing the marker forces that sync without restarting the tunnel (the URL stays the same).
rm -f "$ROOT/data/live/vercel_synced_url"
launchctl print "gui/$(id -u)/co.globalconnect.live" >/dev/null 2>&1 || "$ROOT/scripts/live_install.sh"
echo "Gözetmen WORKER_URL'i yazıp production'a deploy ediyor. İzlemek için: scripts/live_install.sh status"
