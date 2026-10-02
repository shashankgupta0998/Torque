#!/bin/bash
# Review the DATABASE changes of ONE pull request (Alembic migrations + SQLAlchemy models) with the
# migration-reviewer agent and post the result as a PR COMMENT. Runs only when the PR touches
# web_torque/migrations/ or web_torque/app/models/ — otherwise it exits early: no worktree, no model call, $0.
#   qa/review_migration.sh <pr-number>                          NO_POST=1 → do not post · NO_ROUNDTRIP=1 → skip the scratch-DB run
#   LOCAL_BRANCH=<branch> [ISSUE=<n>] [PR_BODY_FILE=<md>] qa/review_migration.sh <label>      eval/local: never posts
#
# Code decides, the agent judges:
#   1. qa/lib/migration_checks.py    static rules on the changed files (ast, no DB) → findings D1… with BLOCKING / REVIEW / NOTE
#   2. qa/lib/migration_roundtrip.py up → down → up on a throwaway local database (skipped when not possible; never the dev DB)
#   3. the agent (trusted definition from THIS checkout, read-only) rules on every finding and adds what syntax cannot show
#   4. qa/lib/migration_gate.py      the report is rejected unless: valid verdict · one ruling per finding · no deterministic
#      BLOCKING dropped or softened · every BLOCKING listed · never SAFE TO MIGRATE with a BLOCKING · every file:line exists
# Exit codes: 0 reviewed · 1 failed (nothing posted) · 4 no database changes
set -uo pipefail

PR="${1:?usage: qa/review_migration.sh <pr-number>}"
MAIN="$(cd "$(dirname "$0")/.." && pwd)"                 # trusted web_torque/
REPO="$(git -C "$MAIN" rev-parse --show-toplevel)"
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
unset ANTHROPIC_API_KEY
TORQE_VENV="${TORQE_VENV:-$MAIN/.venv}"
export TORQE_ENV_FILE="${TORQE_ENV_FILE:-$MAIN/.env}"    # trusted credentials for the scratch database — never the PR's

RUN="$MAIN/qa/runs/migration-$PR-$(date +%Y-%m-%dT%H%M)"; mkdir -p "$RUN"; LOG="$RUN/run.log"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
WT="$REPO/.claude/worktrees/migration-$PR"
cleanup() { [ -d "$WT" ] && git -C "$REPO" worktree remove --force "$WT" >>"$LOG" 2>&1; }
fail() { say "FAILED: $*"; cleanup; exit 1; }
kv()   { grep -E "^$1=" | tail -1 | cut -d= -f2-; }
LIB="$MAIN/qa/lib"

# ---- 1. PR facts (no tokens spent yet)
if [ -n "${LOCAL_BRANCH:-}" ]; then
  HEAD="$LOCAL_BRANCH"; ISSUE="${ISSUE:-none}"; NO_POST=1; REF="$HEAD"
  git -C "$REPO" rev-parse -q --verify "$HEAD^{commit}" >/dev/null || fail "no such local branch: $HEAD"
  python3 - "$RUN/pr.json" "$PR" "$HEAD" "${PR_BODY_FILE:-}" "$(git -C "$REPO" log -1 --format=%s "$HEAD")" <<'PY'
import json, sys
out, num, head, body_file, title = sys.argv[1:]
body = open(body_file).read() if body_file else ""
json.dump({"number": num, "state": "OPEN", "title": title, "body": body, "headRefName": head}, open(out, "w"))
PY
  git -C "$REPO" fetch -q origin main || fail "git fetch failed"
else
  gh pr view "$PR" --json number,state,title,body,headRefName,baseRefName > "$RUN/pr.json" 2>>"$LOG" || fail "cannot read PR #$PR"
  read -r STATE HEAD ISSUE < <(python3 - "$RUN/pr.json" <<'PY'
import json, re, sys
d = json.load(open(sys.argv[1]))
m = re.search(r"(?:Fixes|Closes|Resolves)\s+#(\d+)", d["body"] or "", re.I) or re.match(r"fix/(\d+)-", d["headRefName"])
print(d["state"], d["headRefName"], m.group(1) if m else "none")
PY
)
  [ "$STATE" = "OPEN" ] || fail "PR is $STATE"
  git -C "$REPO" fetch -q origin main "$HEAD" || fail "git fetch failed"
  REF="origin/$HEAD"
fi
BASE=$(git -C "$REPO" merge-base "$REF" origin/main) || fail "no merge base with origin/main"
HEADSHA=$(git -C "$REPO" rev-parse "$REF"); echo "$HEADSHA" > "$RUN/head.sha"

# ---- 2. Does this change touch the database at all? (decided by code — the cheap exit)
PRE=$(python3 "$LIB/migration_checks.py" --repo "$REPO" --base "$BASE" --head "$HEADSHA" 2>>"$LOG") || fail "static checks crashed (see $LOG)"
if [ "$(echo "$PRE" | kv STATUS)" != "db-changes" ]; then
  echo "NO DATABASE CHANGES — $HEAD touches neither web_torque/migrations/ nor web_torque/app/models/; migration review not needed." > "$RUN/result.txt"
  say "no database changes in $HEAD ($(git -C "$REPO" diff --name-only "$BASE" "$HEADSHA" | wc -l | tr -d ' ') files changed elsewhere) — nothing to review, no model call"
  echo "RESULT=NO DATABASE CHANGES"
  exit 4
fi
say "reviewing database changes of PR #$PR ($HEAD): $(echo "$PRE" | kv FILES) file(s) · static: $(echo "$PRE" | kv BLOCKING) BLOCKING, $(echo "$PRE" | kv REVIEW) REVIEW, $(echo "$PRE" | kv NOTE) NOTE"
if [ "$ISSUE" != "none" ]; then
  gh issue view "$ISSUE" --json number,title,body,labels > "$RUN/issue.json" 2>>"$LOG" || { say "cannot read issue #$ISSUE — reviewing without it"; ISSUE=none; rm -f "$RUN/issue.json"; }
fi

# ---- 3. PR code in a separate, detached worktree (read-only for the agent)
[ -e "$WT" ] && git -C "$REPO" worktree remove --force "$WT" >>"$LOG" 2>&1
git -C "$REPO" worktree add -q --detach "$WT" "$HEADSHA" >>"$LOG" 2>&1 || fail "worktree add failed"
git -C "$WT" diff "$BASE"...HEAD > "$RUN/diff.patch"

# ---- 4. Round trip on a throwaway database (runs the PR's migrations — only with the trusted DB routing, only locally)
RT="$RUN/roundtrip.txt"
BASE_HEAD=$(echo "$PRE" | kv BASE_HEAD); [ "$(echo "$PRE" | kv NEW_REVISIONS)" -gt 0 ] || BASE_HEAD=""
if [ "${NO_ROUNDTRIP:-0}" = "1" ]; then
  echo "ROUNDTRIP: SKIPPED — NO_ROUNDTRIP=1" > "$RT"
elif ! git -C "$REPO" diff --quiet "$BASE" "$HEADSHA" -- web_torque/migrations/env.py web_torque/alembic.ini web_torque/app/config.py; then
  echo "ROUNDTRIP: SKIPPED — the PR changes migrations/env.py, alembic.ini or app/config.py (the code that decides WHICH database is used); not running it against a local server" > "$RT"
elif [ ! -x "$TORQE_VENV/bin/python" ]; then
  echo "ROUNDTRIP: SKIPPED — no project venv at $TORQE_VENV (set TORQE_VENV)" > "$RT"
else
  "$TORQE_VENV/bin/python" "$LIB/migration_roundtrip.py" "$WT/web_torque" "$BASE_HEAD" "$RT" >>"$LOG" 2>&1 || echo "ROUNDTRIP: SKIPPED — round-trip script crashed (see run.log)" > "$RT"
fi
[ -z "$(git -C "$WT" status --porcelain)" ] || fail "worktree not clean after the round trip"
say "$(head -1 "$RT" | cut -c1-240)"

# ---- 5. Final deterministic findings (static + round trip) — the agent's input and the gate's reference
FND=$(python3 "$LIB/migration_checks.py" --repo "$REPO" --base "$BASE" --head "$HEADSHA" --roundtrip "$RT" --json "$RUN/findings.json" --md "$RUN/findings.md" 2>>"$LOG") || fail "static checks crashed (see $LOG)"
NBLOCK=$(echo "$FND" | kv BLOCKING)
say "deterministic findings: $NBLOCK BLOCKING · $(echo "$FND" | kv REVIEW) REVIEW · $(echo "$FND" | kv NOTE) NOTE  ($RUN/findings.md)"

# ---- 6. The agent (Opus via its frontmatter), definition injected from the trusted checkout, read-only
python3 "$LIB/agent_def.py" "$MAIN/.claude/agents/migration-reviewer.md" migration-reviewer-trusted > "$RUN/agents.json" || fail "agent def"
REVIEW="$RUN/review.md"
cd "$MAIN"
run_reviewer() {  # $1 = extra instructions (correction pass) · $2 = output suffix
  claude -p --model sonnet "Use the migration-reviewer-trusted agent (foreground) to review the database changes of PR #$PR$([ "$ISSUE" != "none" ] && echo " (linked issue: #$ISSUE)").
- PR code (read-only) is checked out at: $WT  (git base commit: $BASE) — the app is in $WT/web_torque
- Inputs in $RUN/: findings.md (+ findings.json) — deterministic findings to rule on · roundtrip.txt — first line is the scratch-database result · diff.patch · pr.json$([ -f "$RUN/issue.json" ] && echo " · issue.json")
- Allowed Bash, one command per call: git -C $WT diff|log|show|grep …, gh pr view, gh pr diff, gh issue view
$1
Reply with the agent's final message verbatim: the full report starting at the '## 🗄️ Migration review' heading, nothing before or after it." \
    --agents "$RUN/agents.json" \
    --add-dir "$WT" \
    --allowedTools "Agent" "Read" "Grep" "Glob" \
      "Bash(gh pr view:*)" "Bash(gh pr diff:*)" "Bash(gh issue view:*)" \
      "Bash(git -C $WT diff:*)" "Bash(git -C $WT log:*)" "Bash(git -C $WT show:*)" "Bash(git -C $WT grep:*)" \
    --disallowedTools "Edit" "Write" "NotebookEdit" "Read(./qa/evals/**)" "Grep(./qa/evals/**)" "Glob(./qa/evals/**)" "Read(/$WT/web_torque/qa/evals/**)" "Grep(/$WT/web_torque/qa/evals/**)" \
      "Bash(gh pr review:*)" "Bash(gh pr merge:*)" "Bash(gh pr comment:*)" "Bash(gh pr edit:*)" "Bash(gh pr close:*)" "Bash(gh api:*)" \
      "Bash(git push:*)" "Bash(git commit:*)" "Bash(alembic:*)" "Bash(psql:*)" "Bash(python:*)" "Bash(python3:*)" \
    --output-format json > "$RUN/reviewer$2.json" 2>>"$LOG"
  python3 - "$RUN/reviewer$2.json" <<'PY' | tee -a "$LOG"
import json, sys
d = json.load(open(sys.argv[1]))
den = d.get("permission_denials") or []
print(f"migration-reviewer: cost ${d.get('total_cost_usd',0):.2f}, {d.get('duration_ms',0)/1000:.0f}s, denials {len(den)}")
for x in den: print(f"  DENIED {x['tool_name']}: {str(x['tool_input'])[:140]}")
PY
  rm -f "$REVIEW"
  python3 "$LIB/extract_report.py" "$RUN/reviewer$2.json" "## 🗄️ Migration review" "$REVIEW" 2>>"$LOG" || return 1
  # keep exactly the report: drop anything the relaying session added after the footer line
  python3 - "$REVIEW" <<'PY'
import re, sys
t = open(sys.argv[1]).read()
m = re.search(r"^_Automated review by migration-reviewer[^\n]*\n", t, re.M)
if m: open(sys.argv[1], "w").write(t[:m.end()])
PY
}

# ---- 7. Independent checks — the agent's word is not enough. ONE correction pass with the exact list, then give up.
gate() { python3 "$LIB/migration_gate.py" "$REVIEW" "$RUN/findings.json" --wt "$WT" 2>&1; }
run_reviewer "" "" || fail "agent returned no '## 🗄️ Migration review' report (see $RUN/reviewer.json)"
G=$(gate); GRC=$?; echo "$G" | tee -a "$LOG"
if [ $GRC -ne 0 ]; then
  cp "$REVIEW" "$RUN/review.attempt1.md"; echo "$G" > "$RUN/gate_problems.txt"
  say "report rejected by the gate — one correction pass"
  run_reviewer "CORRECTION PASS: your previous report is at $RUN/review.attempt1.md. The runner rejected it for exactly these reasons:
$(echo "$G" | grep '^  BAD' )
Fix ONLY these (re-Read the cited files in the PR worktree for correct line numbers; a deterministic BLOCKING finding stays BLOCKING). Keep everything else, and return the complete corrected report." "-retry" \
    || fail "agent returned no report on the correction pass"
  G=$(gate); GRC=$?; echo "$G" | tee -a "$LOG"
  if [ $GRC -ne 0 ]; then
    mv "$REVIEW" "$RUN/review.rejected.md"
    fail "report still fails the gate after one correction pass — not posting (kept as review.rejected.md)"
  fi
  say "report accepted after the correction pass"
fi
say "gate passed: verdict valid, every deterministic finding ruled on, citations exist"

# ---- 8. Post as a COMMENT (never approve), unless NO_POST=1
if [ "${NO_POST:-0}" = "1" ]; then
  say "NO_POST=1 — not posting. Review at $REVIEW"
else
  "$LIB/gh_post.sh" review "$PR" "$REVIEW" >>"$LOG" 2>&1 || fail "posting review failed"
  say "posted migration review on PR #$PR"
fi
cleanup
grep -m1 "^\*\*Verdict" "$REVIEW"
echo "REVIEW=$REVIEW"
