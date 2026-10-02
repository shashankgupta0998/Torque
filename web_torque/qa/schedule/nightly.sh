#!/bin/bash
# The nightly chain (launchd runs it under `caffeinate -i` — see com.torqe.nightly.plist):
#   app up → QA exploration → orchestrator (resolve conflicts, fix ready issues) → digest → app down
# Every step runs even if an earlier one failed: the digest must always go out and report the failure.
set -uo pipefail
QA="$(cd "$(dirname "$0")/.." && pwd)"; cd "$QA/.."            # web_torque/
export PATH="$HOME/.local/bin:/Library/Frameworks/Python.framework/Versions/3.14/bin:/usr/local/bin:/opt/homebrew/bin:/opt/homebrew/opt/postgresql@16/bin:/usr/bin:/bin"
unset ANTHROPIC_API_KEY
LOG="$QA/runs/nightly-$(date +%Y-%m-%dT%H%M).log"; mkdir -p "$QA/runs"
step() { echo "[$(date +%T)] ▶ $1" | tee -a "$LOG"; shift; "$@" >>"$LOG" 2>&1; rc=$?; echo "[$(date +%T)]   exit $rc" | tee -a "$LOG"; return 0; }

step "app up"        qa/app.sh up
step "QA"            qa/run_qa.sh "${CHARTER:-customer-bookings}"
step "orchestrator"  python3 qa/orchestrator/run.py --max-items "${MAX_ITEMS:-3}"
if [ "${NO_DIGEST_POST:-0}" = "1" ]; then step "digest (local only)" python3 qa/orchestrator/digest.py
else step "digest" python3 qa/orchestrator/digest.py --post; fi
step "app down"      qa/app.sh down
echo "[$(date +%T)] nightly done — log: $LOG" | tee -a "$LOG"
