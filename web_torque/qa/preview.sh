#!/bin/bash
# Ephemeral frontend preview of any git ref, next to the main dev server.
#   qa/preview.sh up   <name> <git-ref> <port>   → worktree + npm ci + vite on <port>; prints URL
#   qa/preview.sh down <name>                    → stop vite, remove worktree
# The preview's /api proxy goes to the main API on :8000 (vite.config.ts), so this covers
# frontend-only changes. PRs that change backend code need their own API (not supported yet).
set -uo pipefail
ACTION="${1:?usage: qa/preview.sh up|down <name> [git-ref] [port]}"; NAME="${2:?name required}"
MAIN="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(git -C "$MAIN" rev-parse --show-toplevel)"
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
WT="$REPO/.claude/worktrees/preview-$NAME"
PIDF="$WT.pid"; LOGF="$WT.log"

down() {
  [ -f "$PIDF" ] && { pkill -P "$(cat "$PIDF")" 2>/dev/null; kill "$(cat "$PIDF")" 2>/dev/null; rm -f "$PIDF"; }
  [ -d "$WT" ] && git -C "$REPO" worktree remove --force "$WT" 2>/dev/null
  rm -f "$LOGF"; return 0
}

case "$ACTION" in
  down) down; echo "preview $NAME stopped" ;;
  up)
    REF="${3:?git ref required}"; PORT="${4:?port required}"
    lsof -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1 && { echo "port $PORT is busy" >&2; exit 1; }
    down
    git -C "$REPO" worktree add -q --detach "$WT" "$REF" || { echo "worktree add failed for $REF" >&2; exit 1; }
    (cd "$WT/web_torque/frontend" && npm ci --silent >"$LOGF" 2>&1) || { echo "npm ci failed (see $LOGF)" >&2; down; exit 1; }
    # Fully detach: redirect the WHOLE background group's stdin/stdout/stderr. Redirecting only vite's output
    # left the wrapping subshell holding the caller's pipe, so `URL=$(qa/preview.sh up ...)` waited forever.
    (cd "$WT/web_torque/frontend" && exec npx vite --port "$PORT" --strictPort) </dev/null >>"$LOGF" 2>&1 &
    echo $! > "$PIDF"
    for _ in $(seq 1 60); do curl -sf -o /dev/null "http://localhost:$PORT" && break; sleep 1; done
    curl -sf -o /dev/null "http://localhost:$PORT" || { echo "vite did not start (see $LOGF)" >&2; down; exit 1; }
    curl -sf -o /dev/null "http://localhost:$PORT/api/v1/../../docs" 2>/dev/null   # proxy smoke (best effort)
    echo "PREVIEW_URL=http://localhost:$PORT"
    echo "PREVIEW_SHA=$(git -C "$WT" rev-parse --short HEAD)"
    ;;
  *) echo "unknown action $ACTION" >&2; exit 1 ;;
esac
