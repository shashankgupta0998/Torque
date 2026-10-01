#!/bin/bash
# Torqe QA pipeline: app-explorer → ticket-triager → issue DRAFTS for human review.
# Never files GitHub issues. Usage: qa/run_qa.sh [charter-name]   (default: customer-bookings)
set -uo pipefail

CHARTER="${1:-customer-bookings}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"          # web_torque/
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"   # claude, npx/node (Playwright MCP), gh
unset ANTHROPIC_API_KEY                            # run on the claude.ai subscription, never a stray API key
cd "$ROOT"

TS=$(date +%Y-%m-%dT%H%M)
RUN="qa/runs/$TS-$CHARTER"
FINDINGS="qa/findings/$TS-$CHARTER.md"
TICKETS="qa/tickets/$TS-$CHARTER"
LOCK=/tmp/torqe-qa.lock
mkdir -p "$RUN"
LOG="$RUN/run.log"

notify() { osascript -e "display notification \"$2\" with title \"Torqe QA: $1\"" >/dev/null 2>&1; echo "[$(date +%T)] [$1] $2" | tee -a "$LOG"; }
fail()   { notify "FAILED" "$1"; exit 1; }

# One run at a time (a scheduled run and a manual /qa must not collide)
mkdir "$LOCK" 2>/dev/null || { echo "Another QA run is in progress — skipping."; exit 0; }
trap 'rmdir "$LOCK"' EXIT

# ---- Preflight: never let an agent report setup problems as app bugs
[ -f "qa/charters/$CHARTER.md" ] || fail "No charter file qa/charters/$CHARTER.md"
curl -sf -o /dev/null localhost:8000/docs || fail "API not running on :8000 — run skipped"
curl -sf -o /dev/null localhost:5173      || fail "Frontend not running on :5173 — run skipped"
# The explorer is useless without its browser: prove the MCP server starts in THIS environment
# Retries: at 03:00 the Mac may be in a low-power wake where npx starts slowly.
MCP_OK=0
for attempt in 1 2 3; do
  MCP_OUT=$(claude mcp list 2>&1)
  if echo "$MCP_OUT" | grep -q "^playwright:.*Connected"; then MCP_OK=1; break; fi
  echo "[$(date +%T)] Playwright MCP not connected (attempt $attempt/3):" >>"$LOG"
  echo "$MCP_OUT" | grep -i -A2 playwright >>"$LOG"
  sleep 30
done
[ "$MCP_OK" -eq 1 ] || fail "Playwright MCP won't connect after 3 tries — see $LOG — run skipped"

# ---- Post-run check: exit 0 is not success. Fail on errors or blocked writes; log cost.
check() {  # $1 = claude json output, $2 = stage name
  python3 - "$1" "$2" "$CHARTER" "$TS" <<'PY'
import json, sys, os
path, stage, charter, ts = sys.argv[1:]
try:
    d = json.load(open(path))
except Exception as e:
    print(f"{stage}: unreadable output ({e})"); sys.exit(1)
denials = d.get("permission_denials") or []
# A blocked read-only Bash command is harmless (agent falls back to Read); a blocked write or browser call is not.
hard = [x for x in denials if x["tool_name"] in ("Write", "Edit") or x["tool_name"].startswith("mcp__")]
new = not os.path.exists("qa/runs/costs.csv")
with open("qa/runs/costs.csv", "a") as f:
    if new: f.write("run,charter,stage,cost_usd,duration_s,denials\n")
    f.write(f"{ts},{charter},{stage},{d.get('total_cost_usd',0):.3f},{d.get('duration_ms',0)/1000:.0f},{len(denials)}\n")
print(f"{stage}: cost ${d.get('total_cost_usd',0):.2f}, {d.get('duration_ms',0)/1000:.0f}s, denials {len(denials)} (hard {len(hard)})")
if d.get("is_error"): print(f"{stage}: is_error=true"); sys.exit(1)
if hard:
    for x in hard: print(f"  BLOCKED {x['tool_name']}: {str(x['tool_input'])[:150]}")
    sys.exit(1)
PY
}

# ---- Stage 1: explore
notify "started" "Exploring charter '$CHARTER'"
claude -p --model sonnet "Use the app-explorer agent (foreground) with this charter:
$(cat "qa/charters/$CHARTER.md")
Write to $FINDINGS. Reply with the agent's final message verbatim. Do not commit, push, or create worktrees." \
  --allowedTools "Agent" "mcp__playwright" "Read" "Grep" "Glob" "Edit(qa/findings/**)" "Write(qa/findings/**)" \
  --disallowedTools "Read(./qa/evals/**)" "Grep(./qa/evals/**)" "Glob(./qa/evals/**)" \
  --output-format json > "$RUN/explorer.json" 2>>"$LOG"
check "$RUN/explorer.json" explorer >>"$LOG" 2>&1 || fail "Explorer failed — see $LOG"
grep -q "## Known issues re-confirmed" "$FINDINGS" 2>/dev/null || fail "Explorer wrote no valid findings file ($FINDINGS)"
# A findings file that says "nothing tested" is a failed run, not a clean one
ACTIONS=$(grep -oE "Browser actions used: (about )?[0-9]+" "$FINDINGS" | grep -oE "[0-9]+$" | head -1)
[ "${ACTIONS:-0}" -gt 0 ] || fail "Explorer used 0 browser actions — void run, not a clean one"

# ---- Stage 2: triage (this run's findings only — old runs are already triaged)
claude -p --model sonnet "Use the ticket-triager agent (foreground).
Inputs: ONLY $FINDINGS and qa/known-issues.md.
Write drafts and INDEX.md to $TICKETS/. Reply with the agent's final message verbatim." \
  --allowedTools "Agent" "Read" "Grep" "Glob" "Edit(qa/tickets/**)" "Write(qa/tickets/**)" "Bash(gh issue list:*)" "Bash(gh issue view:*)" \
  --disallowedTools "Read(./qa/evals/**)" "Bash(gh issue create:*)" "Bash(gh issue edit:*)" "Bash(gh issue comment:*)" "Bash(gh issue close:*)" "Bash(gh api:*)" "Bash(gh pr:*)" \
  --output-format json > "$RUN/triager.json" 2>>"$LOG"
check "$RUN/triager.json" triager >>"$LOG" 2>&1 || fail "Triager failed — see $LOG"
[ -f "$TICKETS/INDEX.md" ] || fail "Triager wrote no INDEX.md in $TICKETS"

# ---- Summary for the human gate
DRAFTS=$(ls "$TICKETS"/0*.md 2>/dev/null | wc -l | tr -d ' ')
if [ "$DRAFTS" -eq 0 ]; then
  notify "done" "No new issues — everything found is already on GitHub"
else
  notify "done" "$DRAFTS new draft(s) to review in $TICKETS"
fi
echo "$TICKETS/INDEX.md"
