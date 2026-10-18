#!/bin/sh
# ASSET AI container entrypoint.
#
# Starts the FastAPI backend on 127.0.0.1:8000 (internal only), waits for its
# /health endpoint, then execs the Next.js standalone server on 0.0.0.0:$PORT
# (default 7860 — the port HF Spaces proxies to the public URL).
set -eu

export PORT="${PORT:-7860}"
# Standalone Next reads HOSTNAME/PORT. Docker may inject a container-id as
# HOSTNAME; force the loopback wildcard so the Spaces proxy always reaches us.
HOSTNAME=0.0.0.0
export HOSTNAME
export API_BASE_URL="${API_BASE_URL:-http://127.0.0.1:8000}"

# Fail loudly instead of booting a public server with the dev secret.
if [ "${ENVIRONMENT:-}" = "production" ]; then
  case "${SECRET_KEY:-}" in
    ""|"dev-insecure-change-me")
      echo "ERROR: SECRET_KEY is missing or still the dev default." >&2
      echo "       Add it under Space Settings > Variables and secrets," >&2
      echo '       restart the Space, and it will boot securely.' >&2
      exit 1
      ;;
  esac
fi

cd /app/apps/api
echo "ASSET API starting on 127.0.0.1:8000 ..."
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 &

# Wait (max ~60s) for the API health endpoint before exposing the web server.
i=0
while ! python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" 2>/dev/null; do
  i=$((i+1))
  if [ "$i" -gt 60 ]; then
    echo "ERROR: ASSET API did not become healthy in time." >&2
    exit 1
  fi
  sleep 1
done
echo "ASSET API healthy."

cd /app/apps/web
echo "ASSET web starting on 0.0.0.0:$PORT ..."
exec node server.js
