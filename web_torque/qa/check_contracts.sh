#!/bin/bash
# Catch frontend↔backend contract mismatches before a browser does.
#   qa/check_contracts.sh                                    full scan of THIS checkout (never posts)
#   qa/check_contracts.sh <PR>                               only what the PR touches; posts a COMMENT (NO_POST=1 → no comment)
#   LOCAL_BRANCH=<branch> qa/check_contracts.sh <label>      only what the branch touches vs origin/main; never posts
#   NO_AGENT=1 …                                             deterministic layer only — $0, for CI
#   MAX_ITEMS=10 (endpoints the agent compares) · BASE_REF=<ref> (compare against something other than origin/main)
#
# Code decides (qa/lib/contract_*.py, no server, no database): the backend route table (AST), the frontend call table,
# which call has no route / the wrong method, which mismatches are NEW in a change, and which endpoints a change touches.
# The agent (trusted definition from this checkout, read-only) only compares RESPONSE SHAPES for that work list.
# THIS script then checks the agent's findings: every item answered · file:line on both sides · every citation exists ·
# no route-mismatch claim the route table contradicts. The verdict is computed here, not by the agent.
# Exit codes: 0 CONTRACT OK or WARNINGS · 2 CONTRACT BROKEN · 1 the check itself failed
set -uo pipefail

MAIN="$(cd "$(dirname "$0")/.." && pwd)"                 # trusted web_torque/
REPO="$(git -C "$MAIN" rev-parse --show-toplevel)"
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
unset ANTHROPIC_API_KEY
ARG="${1:-}"; MAX_ITEMS="${MAX_ITEMS:-10}"; LIB="$MAIN/qa/lib"
if [ -n "${LOCAL_BRANCH:-}" ]; then MODE=local; ID="${ARG:?usage: LOCAL_BRANCH=<branch> qa/check_contracts.sh <label>}"
elif [ -n "$ARG" ]; then MODE=pr; ID="$ARG"
else MODE=full; ID=full; fi
RUN="$MAIN/qa/runs/contracts-$ID-$(date +%Y-%m-%dT%H%M)"; mkdir -p "$RUN"; LOG="$RUN/run.log"
WT="$REPO/.claude/worktrees/contracts-$ID"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
cleanup() { [ "$MODE" != full ] && [ -d "$WT" ] && git -C "$REPO" worktree remove --force "$WT" >>"$LOG" 2>&1; }
fail() { say "FAILED: $*"; cleanup; exit 1; }
kv()   { grep -E "^$1=" | tail -1 | cut -d= -f2-; }

# ---- 1. What are we checking? (full: this checkout · pr/local: the change's head in a detached, read-only worktree)
case "$MODE" in
  full)  ROOT="$MAIN"; LABEL="full scan of $(git -C "$REPO" rev-parse --abbrev-ref HEAD)@$(git -C "$REPO" rev-parse --short HEAD)" ;;
  local) REF="$LOCAL_BRANCH"; LABEL="branch $LOCAL_BRANCH"; NO_POST=1
         git -C "$REPO" fetch -q origin main >>"$LOG" 2>&1 || say "git fetch failed — using the local origin/main" ;;
  pr)    [[ "$ID" =~ ^[0-9]+$ ]] || fail "'$ID' is not a PR number (for a branch use LOCAL_BRANCH=<branch> $0 <label>)"
         gh pr view "$ID" --json state,headRefName,title > "$RUN/pr.json" 2>>"$LOG" || fail "cannot read PR #$ID"
         read -r STATE HEAD < <(python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(d['state'], d['headRefName'])" "$RUN/pr.json")
         [ "$STATE" = "OPEN" ] || fail "PR is $STATE"
         git -C "$REPO" fetch -q origin main "$HEAD" >>"$LOG" 2>&1 || fail "git fetch failed"
         REF="origin/$HEAD"; LABEL="PR #$ID" ;;
esac
DIFF_ARGS=()
if [ "$MODE" != full ]; then
  cleanup
  git -C "$REPO" worktree add -q --detach "$WT" "$REF" >>"$LOG" 2>&1 || fail "worktree add failed for $REF"
  ROOT="$WT/web_torque"
  BASE=$(git -C "$WT" merge-base HEAD "${BASE_REF:-origin/main}") || fail "no merge base with ${BASE_REF:-origin/main}"
  git -C "$WT" rev-parse HEAD > "$RUN/head.sha"
  DIFF_ARGS=(--repo "$WT" --base "$BASE" --head HEAD)
fi

# ---- 2. Deterministic layer: route table × call table, new-vs-base, work list  ($0)
python3 "$LIB/contract_match.py" --root "$ROOT" ${DIFF_ARGS[@]+"${DIFF_ARGS[@]}"} --allowlist "$MAIN/qa/contract-checker/allowlist.json" \
  --json "$RUN/table.json" --md "$RUN/table.md" --worklist "$RUN/worklist.md" --label "$LABEL" --max-items "$MAX_ITEMS" > "$RUN/summary.txt" 2>>"$LOG" \
  || fail "the contract table could not be built (see $LOG)"
S() { kv "$1" < "$RUN/summary.txt"; }
say "$LABEL: $(S CALLS) calls · $(S ROUTES) routes · $(S MATCHED) matched · $(S MISMATCHES) mismatch(es)$([ "$MODE" != full ] && echo ", $(S NEW) new") · $(S ALLOWED) allowlisted · $(S DYNAMIC) unresolvable · $(S ITEMS) item(s) for the agent"

# ---- 3. The agent compares response shapes for the work list — skipped when there is nothing to compare or NO_AGENT=1
FINDINGS="-"
check() { python3 "$LIB/contract_report.py" check "$RUN/table.json" "$RUN/findings.md" "$ROOT"; }
run_agent() {  # $1 = extra instructions (correction pass) · $2 = suffix of the output file
  claude -p --model sonnet "Use the contract-checker-trusted agent (foreground) to check the frontend↔backend contract for: $LABEL.
- Work list (the ONLY items to answer): $RUN/worklist.md
- The code to read is at: $ROOT  (app/ = backend, frontend/src/ = frontend). Cite paths relative to that directory, e.g. frontend/src/services/x.ts:12 and app/schemas/y.py:40.
- Read-only: reply with the report as text.
$1
Reply with the agent's final message verbatim, starting at '## 🔌 Contract findings'." \
    --add-dir "$ROOT" --agents "$RUN/agents.json" \
    --allowedTools "Agent" "Read" "Grep" "Glob" \
    --disallowedTools "Bash" "Edit" "Write" "NotebookEdit" "WebFetch" "WebSearch" \
      "Read(./qa/evals/**)" "Grep(./qa/evals/**)" "Glob(./qa/evals/**)" "Read(/$ROOT/qa/evals/**)" "Grep(/$ROOT/qa/evals/**)" "Glob(/$ROOT/qa/evals/**)" \
    --output-format json > "$RUN/checker$2.json" 2>>"$LOG"
  python3 - "$RUN/checker$2.json" <<'PY' | tee -a "$LOG"
import json, sys
try: d = json.load(open(sys.argv[1]))
except Exception as e: print(f"checker: no usable output ({e})"); sys.exit(0)
den = d.get("permission_denials") or []
print(f"checker: cost ${d.get('total_cost_usd',0):.2f}, {d.get('duration_ms',0)/1000:.0f}s, denials {len(den)}")
for x in den: print(f"  DENIED {x['tool_name']}: {str(x['tool_input'])[:140]}")
if d.get("is_error"): print(f"checker: the claude run itself FAILED — {str(d.get('result',''))[:200]}")
PY
  rm -f "$RUN/findings.md"
  python3 "$LIB/extract_report.py" "$RUN/checker$2.json" "## 🔌 Contract findings" "$RUN/findings.md" 2>>"$LOG"
}
if [ "${NO_AGENT:-0}" = "1" ]; then
  say "NO_AGENT=1 — deterministic layer only"
elif [ "$(S ITEMS)" = "0" ]; then
  say "the change touches no endpoint, service function, response model or mapper — nothing for the agent to compare"
else
  python3 "$LIB/agent_def.py" "$MAIN/.claude/agents/contract-checker.md" contract-checker-trusted > "$RUN/agents.json" || fail "agent def"
  cd "$MAIN" || fail "no trusted checkout"
  say "running contract-checker on $(S ITEMS) item(s)"
  run_agent "" ""
  [ -f "$RUN/findings.md" ] || fail "agent returned no '## 🔌 Contract findings' report (see $LOG)"
  # ---- 4. Independent checks — the agent's word is not enough; ONE correction pass with the exact list
  if ! check > "$RUN/check.txt"; then
    cat "$RUN/check.txt" | tee -a "$LOG"; cp "$RUN/findings.md" "$RUN/findings-rejected.md"
    say "findings rejected — one correction pass"
    run_agent "CORRECTION PASS: your previous report (below) was rejected by the runner's checks. Fix exactly these problems and reply with the complete corrected report. Do not drop a finding to make a check pass unless the check shows the finding is wrong.
$(grep '  BAD' "$RUN/check.txt")
--- previous report ---
$(cat "$RUN/findings-rejected.md")" "-retry"
    [ -f "$RUN/findings.md" ] || fail "agent returned no report on the correction pass"
    check > "$RUN/check.txt" || { cat "$RUN/check.txt" | tee -a "$LOG"; fail "findings still fail the checks after a correction pass — not reported"; }
  fi
  cat "$RUN/check.txt" | tee -a "$LOG"
  FINDINGS="$RUN/findings.md"
fi

# ---- 5. Assemble the report; the verdict is computed from the table and the checked findings
REPORT="$RUN/report.md"
python3 "$LIB/contract_report.py" assemble "$RUN/table.json" "$FINDINGS" "$LABEL" "$REPORT" > "$RUN/verdict.txt" 2>>"$LOG" || fail "could not assemble the report"
VERDICT=$(kv VERDICT < "$RUN/verdict.txt")
cat "$REPORT" >> "$LOG"
if [ "$MODE" = pr ] && [ "${NO_POST:-0}" != "1" ]; then
  "$MAIN/qa/lib/gh_post.sh" comment "$ID" "$REPORT" >>"$LOG" 2>&1 || fail "posting the report on PR #$ID failed — it is at $REPORT"
  say "posted report on PR #$ID"
else
  say "not posting ($([ "$MODE" = pr ] && echo "NO_POST=1" || echo "$MODE mode never posts"))"
fi
cleanup
say "Verdict: $VERDICT — BLOCKING $(kv BLOCKING < "$RUN/verdict.txt") · SHOULD-FIX $(kv SHOULD_FIX < "$RUN/verdict.txt") · NOTE $(kv NOTES < "$RUN/verdict.txt")"
echo "VERDICT=$VERDICT"
echo "REPORT=$REPORT"
[ "$VERDICT" = "CONTRACT BROKEN" ] && exit 2
exit 0
