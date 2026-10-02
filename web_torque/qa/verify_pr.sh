#!/bin/bash
# Browser-verify ONE pull request against the issue it fixes.
#   qa/verify_pr.sh <PR>                         NO_POST=1 → don't comment on the PR
#   LOCAL_BRANCH=<branch> ISSUE=<n> qa/verify_pr.sh <label>   (eval mode: local branch, never posts)
#
#   Phase A  agent (session 1) sees ONLY the BASE preview → writes a spec that must FAIL on base
#   Judge    the RUNNER runs the spec on BASE and PR (3× each, + slowed API) → deterministic proof verdict
#   Phase B  agent (session 2, fresh context) reads the numbers/screenshots, investigates, explores the PR,
#            writes the report — it may DOWNGRADE a verified result, never upgrade a failed one
# The agent definition is injected from this trusted checkout. Previews are always torn down.
set -uo pipefail

PR="${1:?usage: qa/verify_pr.sh <pr-number>}"
MAIN="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(git -C "$MAIN" rev-parse --show-toplevel)"
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
unset ANTHROPIC_API_KEY
RUN="$MAIN/qa/runs/verify-$PR-$(date +%Y-%m-%dT%H%M)"; mkdir -p "$RUN"; LOG="$RUN/run.log"
H="$MAIN/qa/browser/harness.cjs"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
cleanup() { "$MAIN/qa/preview.sh" down "v$PR-base" >/dev/null 2>&1; "$MAIN/qa/preview.sh" down "v$PR-pr" >/dev/null 2>&1; }
fail() { say "FAILED: $*"; cleanup; exit 1; }
trap cleanup EXIT
free_port() { local p=$1; while lsof -iTCP:"$p" -sTCP:LISTEN >/dev/null 2>&1; do p=$((p+1)); done; echo "$p"; }

# ---- 1. PR facts
if [ -n "${LOCAL_BRANCH:-}" ]; then
  HEAD_REF="$LOCAL_BRANCH"; ISSUE="${ISSUE:?ISSUE=<n> required}"; NO_POST=1
  FILES=$(git -C "$REPO" diff --name-only "$(git -C "$REPO" merge-base "$HEAD_REF" origin/main)" "$HEAD_REF")
else
  gh pr view "$PR" --json state,body,headRefName,files > "$RUN/pr.json" 2>>"$LOG" || fail "cannot read PR #$PR"
  read -r STATE HEAD ISSUE < <(python3 - "$RUN/pr.json" <<'PY'
import json, re, sys
d = json.load(open(sys.argv[1]))
m = re.search(r"(?:Fixes|Closes|Resolves)\s+#(\d+)", d["body"] or "", re.I) or re.match(r"fix/(\d+)-", d["headRefName"])
print(d["state"], d["headRefName"], m.group(1) if m else "none")
PY
)
  [ "$STATE" = "OPEN" ] || fail "PR is $STATE"
  [ "$ISSUE" != "none" ] || fail "PR references no issue"
  HEAD_REF="origin/$HEAD"
  FILES=$(python3 -c "import json,sys; print('\n'.join(f['path'] for f in json.load(open(sys.argv[1]))['files']))" "$RUN/pr.json")
  git -C "$REPO" fetch -q origin main "$HEAD" || fail "git fetch failed"
fi
git -C "$REPO" rev-parse "$HEAD_REF" > "$RUN/head.sha"   # lets the reviewer match this report to the exact commit
gh issue view "$ISSUE" --json number,title,body > "$RUN/issue.json" 2>>"$LOG" || fail "cannot read issue #$ISSUE"
if echo "$FILES" | grep -qE '^web_torque/(app|migrations)/'; then
  fail "PR changes backend code — previews only support frontend changes for now (needs a per-PR API)"
fi
echo "$FILES" | grep -q '^web_torque/frontend/' || fail "PR changes no frontend code — nothing to verify in a browser"

git -C "$REPO" diff "$(git -C "$REPO" merge-base "$HEAD_REF" origin/main)" "$HEAD_REF" -- web_torque/frontend > "$RUN/diff.patch"
# ---- 2. Previews
git -C "$REPO" fetch -q origin main
BP=$(free_port "${PORT_BASE:-5273}"); BASE_URL=$("$MAIN/qa/preview.sh" up "v$PR-base" origin/main "$BP" | grep PREVIEW_URL | cut -d= -f2) || true
[ -n "$BASE_URL" ] || fail "base preview failed"
PP=$(free_port $((BP+1))); PR_URL=$("$MAIN/qa/preview.sh" up "v$PR-pr" "$HEAD_REF" "$PP" | grep PREVIEW_URL | cut -d= -f2) || true
[ -n "$PR_URL" ] || fail "PR preview failed"
say "previews: BASE $BASE_URL · PR $PR_URL"

python3 "$MAIN/qa/lib/agent_def.py" "$MAIN/.claude/agents/pr-verifier.md" pr-verifier-trusted > "$RUN/agents.json" || fail "agent def"
COMMON_ALLOW=( "Agent" "Read" "Grep" "Glob" "Write(./qa/runs/$(basename "$RUN")/**)" "Edit(./qa/runs/$(basename "$RUN")/**)" )
MCP_TOOLS=( "mcp__playwright" )
DENY=( "Read(./qa/evals/**)" "Grep(./qa/evals/**)" "Glob(./qa/evals/**)" "Edit(./frontend/**)" "Edit(./app/**)" "Edit(./.claude/**)" "Edit(./qa/browser/harness.cjs)"
       "Bash(git push:*)" "Bash(git commit:*)" "Bash(gh pr:*)" "Bash(gh issue comment:*)" "Bash(gh api:*)" )
cost() { python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(f\"\${d.get('total_cost_usd',0):.2f}, {d.get('duration_ms',0)/1000:.0f}s, denials {len(d.get('permission_denials') or [])}\")" "$1"; }

# ---- 3. Phase A: write the spec against BASE only
SPEC="$RUN/spec.cjs"
say "phase A: agent writes the spec (BASE only)"
claude -p --model sonnet "Use the pr-verifier-trusted agent (foreground) for Layer 1 ONLY (bug proof) for issue #$ISSUE.
- Issue: $RUN/issue.json
- BASE preview (main, bug present): $BASE_URL — this is the ONLY URL you may use in this phase.
- Write the spec to: $SPEC
- Run it yourself with: node $H $SPEC --url $BASE_URL --out $RUN/author --state $RUN/state-base.json
- Stop when it ends RESULT=fail on an assertion matching the bug (or after 3 tries: report COULD NOT REPRODUCE).
Reply with exactly one line: SPEC READY  or  COULD NOT REPRODUCE: <why>" \
  --agents "$RUN/agents.json" \
  --allowedTools "${COMMON_ALLOW[@]}" "${MCP_TOOLS[@]}" "Bash(node $H:*)" "Bash(node qa/browser/harness.cjs:*)" \
  --disallowedTools "${DENY[@]}" \
  --output-format json > "$RUN/phaseA.json" 2>>"$LOG"
say "phase A: $(cost "$RUN/phaseA.json")"
A_OUT=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('result',''))" "$RUN/phaseA.json")

# ---- 4. Judge (deterministic): spec on BASE and PR, 3× each, plus slowed API
PROOF="NEEDS HUMAN"; WHY=""
if echo "$A_OUT" | grep -q "COULD NOT REPRODUCE"; then PROOF="COULD NOT REPRODUCE"; WHY="$A_OUT"
elif [ ! -f "$SPEC" ]; then WHY="agent wrote no spec"
else
  run_h() { node "$H" "$SPEC" --url "$1" --out "$RUN/$2" --state "$RUN/state-$3.json" "${@:4}" > "$RUN/$2.txt" 2>&1; grep -oE "RESULT=[a-z]+" "$RUN/$2.txt" | cut -d= -f2; }
  B=$(run_h "$BASE_URL" judge-base base --repeat 3)
  P=$(run_h "$PR_URL"   judge-pr   pr   --repeat 3)
  run_h "$BASE_URL" slow-base base --slow-api 2000 --repeat 2 >/dev/null
  run_h "$PR_URL"   slow-pr   pr   --slow-api 2000 --repeat 2 >/dev/null
  say "judge: BASE=$B  PR=$P"
  case "$B/$P" in
    fail/pass)   PROOF="VERIFIED" ;;
    pass/*)      PROOF="COULD NOT REPRODUCE"; WHY="spec passes on main — it does not reproduce the bug" ;;
    fail/fail)   PROOF="NOT FIXED"; WHY="the bug assertion still fails on the PR" ;;
    fail/flaky)  PROOF="NEEDS HUMAN"; WHY="PR passes only some runs" ;;
    *)           PROOF="NEEDS HUMAN"; WHY="spec broken or flaky (BASE=$B, PR=$P)" ;;
  esac
fi
# Deterministic regression check: a failure on EVERY PR run and on NO base run is a regression — a fact, not a judgement
if [ "$PROOF" = "VERIFIED" ]; then
  NEW=$(python3 - "$RUN/judge-base/result.json" "$RUN/judge-pr/result.json" <<'PY'
import json, re, sys
norm = lambda x: re.sub(r"\?[^ ]*", "", x)          # ignore query strings
def sets(path, key):
    runs = json.load(open(path))["runs"]
    return [set(norm(x) for x in r.get(key, [])) for r in runs]
out = []
for key in ("failed_requests", "console_errors"):
    base, pr = sets(sys.argv[1], key), sets(sys.argv[2], key)
    always_pr = set.intersection(*pr) if pr else set()
    ever_base = set.union(*base) if base else set()
    out += [f"{key}: {x}" for x in sorted(always_pr - ever_base)]
print("\n".join(out))
PY
)
  if [ -n "$NEW" ]; then PROOF="REGRESSION"; WHY="new on the PR in every run, never on main: $(echo "$NEW" | head -3 | tr '\n' ';')"; fi
fi
# Layer 2 needs real experience timings: reject a spec that measures no time-to-content
if [ -f "$RUN/judge-pr/result.json" ] && ! python3 -c "
import json,sys; r=json.load(open(sys.argv[1]))
sys.exit(0 if any('content_ms' in i for run in r['runs'] for i in run.get('interactions',[])) else 1)" "$RUN/judge-pr/result.json"; then
  [ "$PROOF" = "VERIFIED" ] && { PROOF="NEEDS HUMAN"; WHY="spec measures no time-to-content (Layer 2 impossible)"; }
fi
echo "{\"proof\": \"$PROOF\", \"why\": $(python3 -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$WHY")}" > "$RUN/proof.json"
say "proof verdict: $PROOF ${WHY:+— $WHY}"

# ---- 5. Phase B: investigate + experience review + report (fresh session)
REPORT="$RUN/report.md"
[ -f "$SPEC" ] && { chmod 444 "$SPEC"; SPEC_SUM=$(shasum -a 256 "$SPEC" | cut -d' ' -f1); }   # frozen: phase B must not change it
say "phase B: agent analyses and writes the report"
claude -p --model sonnet "Use the pr-verifier-trusted agent (foreground) for Layers 2, 3 and 4 and the report, for PR #$PR (issue #$ISSUE).
- Proof verdict decided by the runner (binding): $RUN/proof.json
- The PR's code change: $RUN/diff.patch · PR code (read-only): the preview worktree at $REPO/.claude/worktrees/preview-v$PR-pr
- Issue: $RUN/issue.json · Spec: $SPEC · Known issues already filed: qa/known-issues.md (cite KI ids / issue numbers instead of re-diagnosing them)
- Harness results: $RUN/judge-base/result.json, $RUN/judge-pr/result.json (normal API, 3 runs each);
  $RUN/slow-base/result.json, $RUN/slow-pr/result.json (API slowed by 2000 ms). Screenshots are in the run* folders next to each result.json.
- Previews for the short exploratory pass: BASE $BASE_URL · PR $PR_URL
- Do NOT write the report to a file. Return the FULL report (starting with the '## 🌐 Browser verification' heading) as your final message — the runner saves it.
Your Verdict must equal the proof verdict, EXCEPT you may downgrade VERIFIED to REGRESSION or NEEDS HUMAN with evidence.
Reply with the agent's final message verbatim, including the full report." \
  --agents "$RUN/agents.json" \
  --add-dir "$REPO/.claude/worktrees/preview-v$PR-pr" \
  --allowedTools "${COMMON_ALLOW[@]}" "${MCP_TOOLS[@]}" \
  --disallowedTools "${DENY[@]}" "Edit($REPO/.claude/worktrees/**)" "Write($REPO/.claude/worktrees/**)" \
  --output-format json > "$RUN/phaseB.json" 2>>"$LOG"
say "phase B: $(cost "$RUN/phaseB.json")"
# Subagents may not write findings files ("findings must be returned as text") — the runner persists the report.
python3 "$MAIN/qa/lib/extract_report.py" "$RUN/phaseB.json" "## 🌐 Browser verification" "$REPORT" || fail "phase B returned no report"

# ---- 6. Enforce: Layer 4 done, spec untouched, verdict rule, then post
L4=$(python3 - "$REPORT" "$RUN" <<'PY'
import os, re, sys
rep, run = open(sys.argv[1]).read(), sys.argv[2]
cited = set(os.path.basename(p) for p in re.findall(r"[\w./-]+\.png", rep))
existing = {f for _, _, fs in os.walk(run) for f in fs if f.endswith(".png")}
shots = len(cited & existing)
m = re.search(r"### Exploratory pass(.*?)(\n### |\n---|\Z)", rep, re.S)
actions = len(re.findall(r"^\s*\d+\.\s+\S", m.group(1), re.M)) if m else 0
print(shots, actions)
PY
)
read -r SHOTS ACTIONS <<<"$L4"
say "layer 4: $SHOTS real screenshots cited, $ACTIONS exploratory actions"
[ "${SHOTS:-0}" -ge 2 ] || fail "report cites fewer than 2 real screenshots — Layer 4 not done"
[ "${ACTIONS:-0}" -ge 1 ] || fail "report has no exploratory pass — Layer 4 not done"
if [ -n "${SPEC_SUM:-}" ] && [ "$(shasum -a 256 "$SPEC" | cut -d' ' -f1)" != "$SPEC_SUM" ]; then fail "spec was modified after judging — results void"; fi
VERDICT=$(grep -m1 -oE "Verdict: (VERIFIED|NOT FIXED|REGRESSION|COULD NOT REPRODUCE|NEEDS HUMAN)" "$REPORT" 2>/dev/null | cut -d' ' -f2-)
[ -n "$VERDICT" ] || fail "report missing or has no verdict ($REPORT)"
if [ "$VERDICT" != "$PROOF" ]; then
  if [ "$PROOF" = "VERIFIED" ] && { [ "$VERDICT" = "REGRESSION" ] || [ "$VERDICT" = "NEEDS HUMAN" ]; }; then
    say "agent downgraded VERIFIED → $VERDICT (allowed)"
  else
    fail "agent verdict '$VERDICT' contradicts the runner's proof '$PROOF' — not posting"
  fi
fi
if [ "${NO_POST:-0}" = "1" ]; then say "NO_POST — report at $REPORT"
else "$MAIN/qa/lib/gh_post.sh" comment "$PR" "$REPORT" >>"$LOG" 2>&1 && say "posted on PR #$PR"; fi
say "DONE: $VERDICT"
echo "VERDICT=$VERDICT"
echo "REPORT=$REPORT"
echo "SPEC=$SPEC"
