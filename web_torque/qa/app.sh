#!/bin/bash
# Make the Torqe app available for unattended agent runs, and stop ONLY what this script started.
#   qa/app.sh up     → ensure Postgres/Redis are up, start API (:8000) and dev frontend (:5173) if not running
#   qa/app.sh down   → stop the processes `up` started (never touches servers you started yourself)
set -uo pipefail
MAIN="$(cd "$(dirname "$0")/.." && pwd)"             # web_torque/
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/opt/homebrew/opt/postgresql@16/bin:/usr/bin:/bin"   # pg_isready lives in the keg
STATE="$MAIN/qa/orchestrator/app-started.pids"; LOGD="$MAIN/qa/runs"; mkdir -p "$LOGD"
up_ok() { curl -sf -o /dev/null --max-time 3 "$1"; }

case "${1:-}" in
  up)
    pg_isready -q 2>/dev/null || { brew services start postgresql@16 >/dev/null 2>&1; sleep 3; }
    redis-cli ping >/dev/null 2>&1 || { brew services start redis >/dev/null 2>&1; sleep 2; }
    pg_isready -q 2>/dev/null || { echo "postgres is down and could not be started" >&2; exit 1; }
    redis-cli ping >/dev/null 2>&1 || { echo "redis is down and could not be started" >&2; exit 1; }
    : > "$STATE.new"
    if ! up_ok http://localhost:8000/docs; then
      # fully detached (see preview.sh): never hold the caller's pipe
      (cd "$MAIN" && exec .venv/bin/uvicorn app.main:app --port 8000) </dev/null >>"$LOGD/app-api.log" 2>&1 &
      echo "api $!" >> "$STATE.new"
    fi
    if ! up_ok http://localhost:5173; then
      (cd "$MAIN/frontend" && exec npx vite --port 5173 --strictPort) </dev/null >>"$LOGD/app-web.log" 2>&1 &
      echo "web $!" >> "$STATE.new"
    fi
    cat "$STATE.new" >> "$STATE"; rm -f "$STATE.new"
    for _ in $(seq 1 60); do up_ok http://localhost:8000/docs && up_ok http://localhost:5173 && break; sleep 1; done
    up_ok http://localhost:8000/docs || { echo "API did not come up (see $LOGD/app-api.log)" >&2; exit 1; }
    up_ok http://localhost:5173 || { echo "frontend did not come up (see $LOGD/app-web.log)" >&2; exit 1; }
    echo "app up (started by this script: $(cut -d' ' -f1 "$STATE" 2>/dev/null | tr '\n' ' ' | sed 's/ $//' || true))"
    ;;
  down)
    [ -f "$STATE" ] || { echo "nothing to stop (app was not started by qa/app.sh)"; exit 0; }
    while read -r name pid; do
      pkill -P "$pid" 2>/dev/null; kill "$pid" 2>/dev/null && echo "stopped $name (pid $pid)"
    done < "$STATE"
    rm -f "$STATE"
    # wait for graceful shutdown so callers see the real state (uvicorn takes a moment)
    for _ in $(seq 1 15); do up_ok http://localhost:8000/docs || up_ok http://localhost:5173 || break; sleep 1; done
    ;;
  *) echo "usage: qa/app.sh up|down" >&2; exit 2 ;;
esac
