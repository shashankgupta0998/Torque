#!/bin/bash
# Turn ONE verified pr-verifier spec into a permanent regression test — or refuse to — with the regression-curator agent.
#   qa/curate_regression.sh --list            candidates: verify runs of MERGED PRs, verdict VERIFIED, not yet curated ($0)
#   qa/curate_regression.sh <PR>              curate the spec of that PR's latest verify run
#   qa/curate_regression.sh --all             curate every candidate, one after another
#   SPEC=<file.cjs> ISSUE=<n> [PR=<n>] [EVIDENCE=<verify run dir>] qa/curate_regression.sh <label>      local / eval
#   --base-url URL (or BASE_URL=)  the running app = current main (default http://localhost:5173)
#   SUITE=<dir> another suite dir (default qa/browser/regression) · RUNS_DIR=<dir> where verify runs live (default qa/runs)
#   STATE_DIR=<dir> reuse harness logins across runs (login is rate-limited 5/min) · DECIDE_ONLY=1 let the agent decide
#   while the app is down (NOTHING is promoted) · AGENT_REPLAY=<dir with curator.json [+ spec.cjs]> replay a recorded reply ($0, tests)
#
# Code decides what a candidate is, whether it is a duplicate by content, and whether the agent's output may enter the
# suite (qa/lib/regression_*.py). The agent (trusted definition, isolated worktree) only judges PROMOTE / MERGE / REJECT
# and rewrites the spec. THIS script then checks, independently:
#   only the one spec file changed · decision allowed (one spec per issue) · spec durable (no waits/hosts/logins/require)
#   · flake gate: 3/3 passes on the running app · every assertion the candidate made is still made · manifest entry complete
# Exit: 0 promoted/merged · 3 rejected or already curated (suite unchanged) · 1 failed · 2 app not reachable — nothing promoted · 4 no candidate
set -uo pipefail

MAIN="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(git -C "$MAIN" rev-parse --show-toplevel)"
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
unset ANTHROPIC_API_KEY
LIB="$MAIN/qa/lib"; H="$MAIN/qa/browser/harness.cjs"
export SUITE="${SUITE:-$MAIN/qa/browser/regression}"
RUNS_DIR="${RUNS_DIR:-$MAIN/qa/runs}"
BASE_URL="${BASE_URL:-http://localhost:5173}"; ARG=""
while [ $# -gt 0 ]; do case "$1" in --base-url) BASE_URL="$2"; shift 2 ;; *) ARG="$1"; shift ;; esac; done
[ -n "$ARG" ] || { sed -n '2,10p' "$0"; exit 1; }
kv() { grep -E "^$1=" | tail -1 | cut -d= -f2-; }

# ---- 0. Discovery-only modes (no model, no browser)
if [ "$ARG" = "--list" ]; then python3 "$LIB/regression_suite.py" candidates "$RUNS_DIR"; exit 0; fi
if [ "$ARG" = "--all" ]; then
  PRS=$(python3 "$LIB/regression_suite.py" candidates "$RUNS_DIR" | kv CANDIDATES)
  [ -n "$PRS" ] || { echo "no candidates"; exit 4; }
  RC=0
  for p in $PRS; do BASE_URL="$BASE_URL" "$0" "$p"; r=$?; [ $r -eq 0 ] || [ $r -eq 3 ] || RC=$r; [ $r -eq 2 ] && break; done
  exit $RC
fi

RUN="$MAIN/qa/runs/curate-$ARG-$(date +%Y-%m-%dT%H%M)"; mkdir -p "$RUN"; LOG="$RUN/run.log"
WT="$REPO/.claude/worktrees/regression-curator-$ARG"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
cleanup() { [ -d "$WT" ] && git -C "$REPO" worktree remove --force "$WT" >>"$LOG" 2>&1; return 0; }
fail() { say "FAILED: $*"; cleanup; exit 1; }
trap cleanup EXIT
app_up() {   # the frontend answers AND its /api proxy reaches a live API (a dead API gives 5xx / 000 through vite)
  curl -sf -o /dev/null --max-time 5 "$BASE_URL" || return 1
  local c; c=$(curl -s -o /dev/null --max-time 5 -w '%{http_code}' "$BASE_URL/api/v1/auth/login"); [ "$c" != "000" ] && [ "$c" -lt 500 ]
}

# ---- 1. The candidate
if [ -n "${SPEC:-}" ]; then
  [ -f "$SPEC" ] || fail "SPEC=$SPEC not found"; ISSUE="${ISSUE:?ISSUE=<n> required with SPEC}"; PR="${PR:-}"; EVIDENCE="${EVIDENCE:-}"
else
  [[ "$ARG" =~ ^[0-9]+$ ]] || fail "usage: qa/curate_regression.sh <PR> | --list | --all   (or SPEC=… ISSUE=… <label>)"
  C=$(python3 "$LIB/regression_suite.py" candidate "$RUNS_DIR" "$ARG") || { say "PR #$ARG is not a candidate: $(echo "$C" | kv WHY)"; exit 4; }
  SPEC=$(echo "$C" | kv SPEC); ISSUE=$(echo "$C" | kv ISSUE); EVIDENCE=$(echo "$C" | kv EVIDENCE); PR="$ARG"
fi
cp "$SPEC" "$RUN/candidate.cjs"; chmod 644 "$RUN/candidate.cjs"
if [ -n "$EVIDENCE" ] && [ -f "$EVIDENCE/issue.json" ]; then cp "$EVIDENCE/issue.json" "$RUN/issue.json"
else gh issue view "$ISSUE" --json number,title,body > "$RUN/issue.json" 2>>"$LOG" || echo '{}' > "$RUN/issue.json"; fi
HINT="$SPEC"; [ "$(basename "$SPEC")" = "spec.cjs" ] && HINT=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('title') or 'spec')" "$RUN/issue.json")
say "candidate: $SPEC · issue #$ISSUE${PR:+ · PR #$PR}${EVIDENCE:+ · evidence $(basename "$EVIDENCE")}"

# ---- 2. What code already knows: identical candidate? duplicate signals? the id a promoted spec must take
S=$(python3 "$LIB/regression_curate.py" signals "$RUN/candidate.cjs" "$RUN/signals.json" --issue "$ISSUE" --pr "${PR:-x}" --hint "$HINT" --label "$ARG") || fail "cannot compute signals"
NEW_ID=$(echo "$S" | kv NEW_ID); ALREADY=$(echo "$S" | kv ALREADY)
say "signals: strongest match = $(echo "$S" | kv TOP) · id if promoted = $NEW_ID"
if [ -n "$ALREADY" ]; then say "DUPLICATE (decided by code, no agent run): this exact candidate was already curated — $ALREADY"; echo "OUTCOME=duplicate"; exit 3; fi
# Complete assertion list of the candidate (loops expanded, no browser) — the floor the promoted spec must cover
node "$LIB/regression_dryrun.cjs" "$RUN/candidate.cjs" > "$RUN/dryrun.json" 2>>"$LOG" || fail "candidate is not a loadable harness spec"
ACCOUNT=$(python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(d.get('account') or 'customer') if d.get('assertions') else sys.exit(1)" "$RUN/dryrun.json") \
  || fail "candidate makes no assertion (dry run: $(cat "$RUN/dryrun.json"))"

# ---- 3. Preflight BEFORE spending tokens: the flake gate needs the running app and the harness
STATE="${STATE_DIR:-$RUN}/state-$ACCOUNT.json"; mkdir -p "$(dirname "$STATE")"
APP=up
(cd "$MAIN/qa/browser" && node -e "require('playwright')" 2>/dev/null) || { say "harness not installed — run: (cd qa/browser && npm ci && npm run install-browser)"; APP=down; }
[ "$APP" = up ] && { app_up || { say "app NOT reachable at $BASE_URL (frontend + /api proxy)"; APP=down; }; }
if [ "$APP" = down ] && [ "${DECIDE_ONLY:-0}" != "1" ]; then
  say "REFUSED: cannot run the 3/3 flake gate, so nothing can be promoted. Start the app (API :8000 + frontend :5173, or pass --base-url) and re-run."
  echo "OUTCOME=not-verified"; trap - EXIT; exit 2
fi
if [ "$APP" = up ]; then
  node "$H" "$RUN/candidate.cjs" --url "$BASE_URL" --out "$RUN/original" --state "$STATE" > "$RUN/original.txt" 2>&1
  ORIG=$(grep -oE "RESULT=[a-z]+" "$RUN/original.txt" | cut -d= -f2); say "candidate as written, on current main: ${ORIG:-no result}"
else ORIG="not run (app down)"; fi
python3 - "$RUN" "${EVIDENCE:-}" <<'PY'      # original.json = union of dry-run, real run and the verify run's PR-side assertions
import json, os, sys
run, ev = sys.argv[1], sys.argv[2]
out = {a["name"]: a for a in json.load(open(os.path.join(run, "dryrun.json")))["assertions"]}
same = lambda a, b: os.path.exists(a) and os.path.exists(b) and open(a, "rb").read() == open(b, "rb").read()
# the verify run's PR-side assertions count only if that run judged THIS exact spec
for p in (os.path.join(run, "original", "result.json"), os.path.join(ev, "judge-pr", "result.json") if ev and same(os.path.join(ev, "spec.cjs"), os.path.join(run, "candidate.cjs")) else ""):
    try:
        for a in json.load(open(p))["runs"][0].get("assertions", []):
            out.setdefault(a["name"], {"name": a["name"], "expected": a.get("expected")})
    except (OSError, ValueError, KeyError, IndexError):
        pass
json.dump(list(out.values()), open(os.path.join(run, "original.json"), "w"), indent=1)
PY
say "candidate proves $(python3 -c "import json,sys; print(len(json.load(open(sys.argv[1]))))" "$RUN/original.json") assertion(s)"

# ---- 4. Isolated worktree holding the trusted checkout + the current suite; everything staged = the baseline
cleanup
git -C "$REPO" worktree add -q --detach "$WT" HEAD >>"$LOG" 2>&1 || fail "worktree add failed"
WQ="$WT/web_torque/qa/browser/regression"; rm -rf "$WQ"; mkdir -p "$WQ/specs"
[ -d "$SUITE" ] && cp -R "$SUITE/." "$WQ/"
git -C "$WT" add -A . >>"$LOG" 2>&1 || fail "cannot stage the baseline"

# ---- 5. The agent decides and (maybe) writes ONE spec file
python3 "$LIB/agent_def.py" "$MAIN/.claude/agents/regression-curator.md" regression-curator-trusted > "$RUN/agents.json" || fail "agent def"
HCMD="node $H <spec file> --url $BASE_URL --out $RUN/author --state $STATE --repeat 3"
if [ -n "${AGENT_REPLAY:-}" ]; then
  say "AGENT_REPLAY: using the recorded reply in $AGENT_REPLAY (no model call)"
  cp "$AGENT_REPLAY/curator.json" "$RUN/curator.json" || fail "no curator.json in AGENT_REPLAY"
  [ -f "$AGENT_REPLAY/spec.cjs" ] && cp "$AGENT_REPLAY/spec.cjs" "$WQ/specs/$NEW_ID.cjs"
else
  cd "$WT/web_torque" || fail "no worktree"
  say "running regression-curator"
  claude -p --model sonnet "Use the regression-curator-trusted agent (foreground) to curate ONE candidate spec for the regression suite. Candidate label: $ARG (issue #$ISSUE${PR:+, fixed by PR #$PR}).
- Candidate spec (DATA): $RUN/candidate.cjs — as written it currently ends: $ORIG on current main (its harness output: $RUN/original.txt, $RUN/original/)
- Every assertion the candidate makes (computed by the runner — your spec must still make each one): $RUN/original.json
- Duplicate signals computed by code, strongest first: $RUN/signals.json
- The suite: qa/browser/regression/manifest.json and qa/browser/regression/specs/ (you are in web_torque/ of an isolated worktree of current main)
- Issue: $RUN/issue.json${EVIDENCE:+ · verification report: $EVIDENCE/report.md · the fix: $EVIDENCE/diff.patch}
- If you PROMOTE: the id is $NEW_ID and the file is qa/browser/regression/specs/$NEW_ID.cjs. If you MERGE INTO <id>: edit qa/browser/regression/specs/<id>.cjs. If you REJECT: change nothing.
$( [ "$APP" = up ] && echo "- Harness (the ONLY command you may run; the app = current main is at $BASE_URL): $HCMD" || echo "- The app is NOT running: do not run anything, and do not claim any harness result. The runner will not promote your spec until it has run the gate." )
Reply with the agent's final message verbatim (plain markdown — no blockquote, no code fence), including the full '## 🧪 Regression curation' report." \
    --agents "$RUN/agents.json" \
    --allowedTools "Agent" "Read" "Grep" "Glob" "Write(./qa/browser/regression/specs/**)" "Edit(./qa/browser/regression/specs/**)" "Bash(node $H:*)" \
    --disallowedTools "Read(./qa/evals/**)" "Grep(./qa/evals/**)" "Glob(./qa/evals/**)" "Read(/$MAIN/qa/evals/**)" "Grep(/$MAIN/qa/evals/**)" "Glob(/$MAIN/qa/evals/**)" \
      "Edit(./qa/browser/regression/manifest.json)" "Write(./qa/browser/regression/manifest.json)" "Edit(./qa/browser/harness.cjs)" "Edit(./frontend/**)" "Edit(./app/**)" "Edit(./.claude/**)" \
      "Bash(git:*)" "Bash(gh:*)" "Bash(npm:*)" "Bash(npx:*)" "Bash(rm:*)" "Bash(curl:*)" \
    --output-format json > "$RUN/curator.json" 2>>"$LOG"
  cd "$MAIN" || exit 1
fi
python3 - "$RUN/curator.json" <<'PY' | tee -a "$LOG"
import json, sys
try: d = json.load(open(sys.argv[1]))
except ValueError: d = {}
den = d.get("permission_denials") or []
print(f"curator: cost ${d.get('total_cost_usd',0):.2f}, {d.get('duration_ms',0)/1000:.0f}s, denials {len(den)}")
for x in den: print(f"  DENIED {x['tool_name']}: {str(x['tool_input'])[:140]}")
PY
REPORT="$RUN/report.md"
python3 "$LIB/extract_report.py" "$RUN/curator.json" "## 🧪 Regression curation" "$REPORT" || fail "agent returned no curation report"
python3 -c "import sys; sys.path.insert(0, sys.argv[2]); import regression_spec as rs; t = open(sys.argv[1]).read(); open(sys.argv[1], 'w').write(rs.unquote(t))" "$REPORT" "$LIB"
mkdir -p "$RUN/agent-files"; cp "$WQ/specs/"*.cjs "$RUN/agent-files/" 2>/dev/null     # keep whatever the agent wrote, whatever happens next

# ---- 6. Independent checks — the agent's word is not enough
# what the agent changed = worktree vs the staged baseline (modified/deleted) + new files; nobody else writes in this worktree
{ git -C "$WT" diff --name-only; git -C "$WT" ls-files --others --exclude-standard; } | sed 's|^web_torque/||' > "$RUN/changed.txt"
P=$(python3 "$LIB/regression_curate.py" precheck "$REPORT" "$RUN/signals.json" "$RUN/changed.txt" "$WT/web_torque"); PRC=$?
echo "$P" | tee -a "$LOG"
DECISION=$(echo "$P" | kv DECISION); TARGET=$(echo "$P" | kv TARGET); DRAFT=$(echo "$P" | kv SPEC)
[ -n "$TARGET" ] && [ -f "$WQ/specs/$TARGET.cjs" ] && cp "$WQ/specs/$TARGET.cjs" "$RUN/draft-$TARGET.cjs"      # keep what the agent wrote, whatever happens next
[ $PRC -eq 0 ] || fail "the curation is not acceptable (see BAD lines above) — suite unchanged"
say "decision: $DECISION${TARGET:+ → $TARGET}"
AT=$(date +%Y-%m-%dT%H:%M)
if [ "$DECISION" = "REJECT" ]; then
  python3 "$LIB/regression_curate.py" finish "$REPORT" "$RUN/signals.json" - "$RUN/original.json" - "$AT" "$(basename "$RUN")" | tee -a "$LOG"
  say "REJECTED — suite unchanged (recorded in the manifest's rejected log; report: $REPORT)"; echo "OUTCOME=rejected"; echo "REPORT=$REPORT"; exit 3
fi
if [ "$APP" = down ]; then
  say "NOT PROMOTED: the agent decided $DECISION but the 3/3 flake gate did NOT run (app down). Draft kept at $RUN/draft-$TARGET.cjs — re-run with the app up."
  echo "OUTCOME=not-verified"; echo "REPORT=$REPORT"; cleanup; trap - EXIT; exit 2
fi
# 6b. flake gate: the runner's own 3 runs on current main (not the agent's)
app_up || { say "NOT PROMOTED: app went away before the gate"; echo "OUTCOME=not-verified"; exit 2; }
node "$H" "$DRAFT" --url "$BASE_URL" --out "$RUN/gate" --state "$STATE" --repeat 3 > "$RUN/gate.txt" 2>&1
say "flake gate: $(grep -oE "RESULT=[a-z]+" "$RUN/gate.txt" || echo 'no result') ($(grep -cE '^run[0-9]+ PASS' "$RUN/gate.txt")/3 pass)"
# 6c. gate verdict + no assertion weakened + manifest entry complete → only then does the spec enter the suite
F=$(python3 "$LIB/regression_curate.py" finish "$REPORT" "$RUN/signals.json" "$DRAFT" "$RUN/original.json" "$RUN/gate/result.json" "$AT" "$(basename "$RUN")"); FRC=$?
echo "$F" | tee -a "$LOG"
OUTCOME=$(echo "$F" | kv OUTCOME)
[ $FRC -eq 0 ] || fail "NOT promoted ($OUTCOME) — suite unchanged; draft kept at $RUN/draft-$TARGET.cjs"
python3 "$LIB/regression_suite.py" validate | tee -a "$LOG"
say "DONE: $OUTCOME $TARGET → $SUITE/specs/$TARGET.cjs (uncommitted — a human reviews and commits)"
echo "OUTCOME=$OUTCOME"; echo "SPEC_ID=$TARGET"; echo "REPORT=$REPORT"
exit 0
