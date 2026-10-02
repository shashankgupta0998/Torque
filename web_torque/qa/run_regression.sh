#!/bin/bash
# Run the permanent browser regression suite against a RUNNING app. No model involved ($0).
#   qa/run_regression.sh [--base-url URL] [--only <id>]        default URL http://localhost:5173 (or BASE_URL=)
#   SUITE=<dir> another suite (default qa/browser/regression) · STATE_DIR=<dir> reuse harness logins across runs
#
# Every ACTIVE spec in the manifest runs once through qa/browser/harness.cjs. A spec that is not green is re-run until
# there are 3 results, so one red run is classified, not guessed (rules + tests: qa/lib/regression_suite.py):
#   pass      green first time
#   fail      never passes: the guarded bug is back (or the behaviour changed)            → exit 1
#   broken    never runs to the end: a control/page the spec needs is gone               → exit 1
#   weakened  green, but an assertion recorded at promotion is no longer made            → exit 1
#   flaky     passes only sometimes → QUARANTINED in the manifest (entry + file kept, skipped from now on) → exit 3
# Per-spec results go to the run dir (qa/runs/regression-<time>/) and to the manifest (last_result, history, flakes).
# Exit: 0 all pass · 1 a real failure · 2 cannot run (app unreachable, harness missing, manifest inconsistent) · 3 only new quarantines
set -uo pipefail

MAIN="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
LIB="$MAIN/qa/lib"; H="$MAIN/qa/browser/harness.cjs"
export SUITE="${SUITE:-$MAIN/qa/browser/regression}"
BASE_URL="${BASE_URL:-http://localhost:5173}"; ONLY=""
while [ $# -gt 0 ]; do case "$1" in --base-url) BASE_URL="$2"; shift 2 ;; --only) ONLY="$2"; shift 2 ;; *) echo "unknown argument $1" >&2; exit 2 ;; esac; done
RUN="$MAIN/qa/runs/regression-$(date +%Y-%m-%dT%H%M%S)"; mkdir -p "$RUN"; LOG="$RUN/run.log"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
kv()   { grep -E "^$1=" | tail -1 | cut -d= -f2-; }

# ---- 1. Preflight: a suite that cannot run must say so loudly, never look green
python3 "$LIB/regression_suite.py" validate >>"$LOG" 2>&1 || { cat "$LOG"; say "CANNOT RUN: the manifest and the spec files disagree (see above) — fix $SUITE/manifest.json"; exit 2; }
(cd "$MAIN/qa/browser" && node -e "require('playwright')" 2>/dev/null) || { say "CANNOT RUN: harness not installed — run: (cd qa/browser && npm ci && npm run install-browser)"; exit 2; }
curl -sf -o /dev/null --max-time 5 "$BASE_URL" || { say "CANNOT RUN: nothing answers at $BASE_URL — start the frontend (npm run dev) or pass --base-url"; exit 2; }
CODE=$(curl -s -o /dev/null --max-time 5 -w '%{http_code}' "$BASE_URL/api/v1/auth/login")
{ [ "$CODE" != "000" ] && [ "$CODE" -lt 500 ]; } || { say "CANNOT RUN: the frontend at $BASE_URL is up but its /api proxy is not (HTTP $CODE) — start the API (python run_dev.py)"; exit 2; }

SPECS=$(python3 "$LIB/regression_suite.py" active)
[ -n "$ONLY" ] && SPECS=$(echo "$SPECS" | grep -E "^$ONLY " || true)
N=$(echo "$SPECS" | grep -c . || true)
say "regression suite: $N active spec(s) against $BASE_URL · $(python3 "$LIB/regression_suite.py" list | tail -1)"
[ "$N" -gt 0 ] || { say "nothing to run$([ -n "$ONLY" ] && echo " (no active spec '$ONLY')" || echo " — the suite is empty; promote one with qa/curate_regression.sh")"; exit 0; }

# ---- 2. Run each spec; classify anything that is not green with two more runs
AT=$(date +%Y-%m-%dT%H:%M); : > "$RUN/outcomes.txt"
while read -r ID ACCOUNT; do
  [ -n "$ID" ] || continue
  STATE="${STATE_DIR:-$RUN}/state-$ACCOUNT.json"; mkdir -p "$(dirname "$STATE")"
  node "$H" "$SUITE/specs/$ID.cjs" --url "$BASE_URL" --out "$RUN/$ID" --state "$STATE" > "$RUN/$ID.txt" 2>&1
  RESULTS=("$RUN/$ID/result.json")
  MORE=$(python3 "$LIB/regression_suite.py" rerun "${RESULTS[@]}")
  if [ "$MORE" -gt 0 ]; then
    say "  $ID: first run not green — re-running ${MORE}× to tell a failure from a flake"
    node "$H" "$SUITE/specs/$ID.cjs" --url "$BASE_URL" --out "$RUN/$ID-rerun" --state "$STATE" --repeat "$MORE" > "$RUN/$ID-rerun.txt" 2>&1
    RESULTS+=("$RUN/$ID-rerun/result.json")
  fi
  R=$(python3 "$LIB/regression_suite.py" record "$ID" "$AT" "$(basename "$RUN")" "${RESULTS[@]}")
  OUT=$(echo "$R" | kv OUTCOME); echo "$ID $OUT" >> "$RUN/outcomes.txt"
  case "$OUT" in
    pass)  say "  PASS         $ID" ;;
    flaky) say "  QUARANTINED  $ID — flaky ($(echo "$R" | kv RUNS)); kept in the suite, skipped until a human runs: python3 qa/lib/regression_suite.py unquarantine $ID" ;;
    *)     say "  $(echo "$OUT" | tr a-z A-Z)       $ID — runs: $(echo "$R" | kv RUNS)"; grep -hE "^run[0-9]+ " "$RUN/$ID.txt" | head -3 | sed 's/^/      /' | tee -a "$LOG" ;;
  esac
done <<< "$SPECS"

# ---- 3. Verdict
python3 - "$RUN/outcomes.txt" "$LIB" <<'PY' | tee -a "$LOG"; RC=${PIPESTATUS[0]}
import sys
sys.path.insert(0, sys.argv[2])
import regression_suite as s
o = dict(l.split() for l in open(sys.argv[1]) if l.strip())
count = lambda k: sum(v == k for v in o.values())
print(f"REGRESSION: {count('pass')}/{len(o)} pass · fail {count('fail')} · broken {count('broken')} · weakened {count('weakened')} · quarantined now {count('flaky')}")
sys.exit(s.suite_exit(o))
PY
say "results: $RUN (per spec: <id>/result.json, screenshots, trace.zip) · manifest updated: $SUITE/manifest.json"
exit "$RC"
