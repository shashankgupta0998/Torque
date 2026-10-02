#!/bin/bash
# Fix ONE AFK GitHub issue with the issue-fixer agent, in an isolated git worktree.
# The agent edits + tests; THIS script independently re-verifies and commits. Never pushes.
#
#   qa/fix_issue.sh <issue>                               fresh fix on a new fix/<issue>-* branch
#   REVIEW_FILE=<review.md> ROUND=<n> qa/fix_issue.sh <issue>   revise the existing branch per a review
#
# The agent definition is injected from THIS (trusted) checkout via --agents, so a branch can
# never change its own fixer's instructions, and fixer changes take effect without a merge.
# Exit codes: 0 committed · 1 failed/blocked · 3 revision made no code change (agent disputed all items)
set -uo pipefail

N="${1:?usage: qa/fix_issue.sh <issue-number>}"
MAIN="$(cd "$(dirname "$0")/.." && pwd)"                 # trusted main checkout's web_torque/
REPO="$(git -C "$MAIN" rev-parse --show-toplevel)"        # Torque/
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
unset ANTHROPIC_API_KEY
export TORQE_VENV="$MAIN/.venv"                           # worktrees reuse the main venv for pytest
REVISE="${REVIEW_FILE:-}"; ROUND="${ROUND:-1}"

LOGDIR="$MAIN/qa/runs/fix-$N$([ -n "$REVISE" ] && echo "-rev$ROUND")-$(date +%Y-%m-%dT%H%M)"; mkdir -p "$LOGDIR"; LOG="$LOGDIR/run.log"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
fail() { say "FAILED: $*"; osascript -e "display notification \"$*\" with title \"Torqe fix #$N: FAILED\"" >/dev/null 2>&1; exit 1; }

# ---- 1. Deterministic preflight on the issue (before spending any tokens)
gh issue view "$N" --json state,title,labels,body > "$LOGDIR/issue.json" 2>>"$LOG" || fail "cannot read issue #$N"
read -r STATE LABELS TITLE < <(python3 -c "
import json,sys; d=json.load(open(sys.argv[1]))
print(d['state'], ','.join(l['name'] for l in d['labels']), d['title'])" "$LOGDIR/issue.json")
[ "$STATE" = "OPEN" ]              || fail "issue is $STATE"
[[ ",$LABELS," == *",AFK,"* ]]     || fail "issue lacks the AFK label"
[[ ",$LABELS," != *",HITL,"* ]]    || fail "issue is HITL — needs a human decision"
# "## Blocked by" — every referenced issue/PR must be closed or merged
for ref in $(python3 -c "
import json,re,sys; b=json.load(open(sys.argv[1]))['body'] or ''
m=re.search(r'##\s*Blocked by(.*?)(\n## |\Z)', b, re.S)
print(' '.join(sorted(set(re.findall(r'#(\d+)', m.group(1))))) if m else '')" "$LOGDIR/issue.json"); do
  st=$(gh issue view "$ref" --json state -q .state 2>/dev/null || gh pr view "$ref" --json state -q .state 2>/dev/null)
  case "$st" in CLOSED|MERGED) ;; *) fail "blocked by #$ref (state: ${st:-unknown})";; esac
done

# ---- 2. Worktree: fresh branch from origin/main, or the existing one in revision mode
SLUG=$(echo "$TITLE" | sed -E 's/^\[S[0-9]\] *//' | tr 'A-Z' 'a-z' | sed -E 's/[^a-z0-9]+/-/g; s/^-|-$//g' | cut -c1-40 | sed 's/-$//')
BRANCH="${FIX_BRANCH:-fix/$N-$SLUG}"                      # FIX_BRANCH/FIX_WT: test harness overrides (revision-path tests)
WT="${FIX_WT:-$REPO/.claude/worktrees/fix-$N}"
if [ -n "$REVISE" ]; then
  [ -f "$REVISE" ] || fail "review file not found: $REVISE"
  [ -d "$WT" ] && git -C "$WT" rev-parse --verify -q "$BRANCH" >/dev/null || fail "revision mode needs the existing worktree $WT on $BRANCH"
  [ -z "$(git -C "$WT" status --porcelain -- . ':!web_torque/qa/prs')" ] || fail "worktree has uncommitted changes — refusing to revise"
  cp "$REVISE" "$WT/web_torque/qa/prs/$N.review-round$ROUND.md"
  cd "$WT/web_torque"
  say "revision round $ROUND on $BRANCH"
else
  [ -e "$WT" ] && fail "worktree $WT already exists (remove: git worktree remove $WT)"
  git -C "$REPO" show-ref --quiet "refs/heads/$BRANCH" && fail "branch $BRANCH already exists"
  git -C "$REPO" fetch -q origin main || fail "git fetch failed"
  for f in web_torque/qa/verify.sh web_torque/frontend/vitest.config.ts; do
    git -C "$REPO" cat-file -e "origin/main:$f" 2>/dev/null || fail "$f is not on origin/main — merge the fixer infrastructure first"
  done
  git -C "$REPO" worktree add -q -b "$BRANCH" "$WT" origin/main >>"$LOG" 2>&1 || fail "worktree add failed"
  cd "$WT/web_torque" || fail "no web_torque/ in worktree"
  say "worktree ready: $WT on $BRANCH"
  (cd frontend && npm ci --silent >>"$LOG" 2>&1) || fail "npm ci failed in worktree"
fi

# ---- 3. Run the TRUSTED agent definition with harness-enforced limits
python3 "$MAIN/qa/lib/agent_def.py" "$MAIN/.claude/agents/issue-fixer.md" issue-fixer-trusted > "$LOGDIR/agents.json" || fail "cannot build agent definition"
if [ -n "$REVISE" ]; then
  TASK="Use the issue-fixer-trusted agent (foreground) in REVISION MODE, round $ROUND, for GitHub issue #$N.
Your previous fix is committed on branch $BRANCH. The reviewer's review is at qa/prs/$N.review-round$ROUND.md.
Follow the agent's 'Revision mode' section. The current directory is web_torque/ in the isolated worktree."
else
  TASK="Use the issue-fixer-trusted agent (foreground) to fix GitHub issue #$N.
You are already on branch $BRANCH in an isolated worktree; the current directory is web_torque/."
fi
say "running issue-fixer on #$N"
claude -p --model sonnet "$TASK
Reply with the agent's final message verbatim." \
  --agents "$LOGDIR/agents.json" \
  --allowedTools "Agent" "Read" "Grep" "Glob" "Edit(./**)" "Write(./**)" \
    "Bash(gh issue view:*)" "Bash(git status:*)" "Bash(git diff:*)" "Bash(git log:*)" "Bash(git show:*)" "Bash(git branch --show-current)" \
    "Bash(cd:*)" "Bash(npm test:*)" "Bash(npx vitest:*)" "Bash(npx tsc:*)" "Bash(npx eslint:*)" "Bash(npm run lint:*)" \
    "Bash(qa/verify.sh:*)" "Bash(./qa/verify.sh:*)" "Bash(bash qa/verify.sh:*)" "Bash($WT/web_torque/qa/verify.sh:*)" \
    "Bash(tail:*)" "Bash(head:*)" "Bash(pytest:*)" "Bash($TORQE_VENV/bin/pytest:*)" "Bash($TORQE_VENV/bin/python -m pytest:*)" \
  --disallowedTools "Edit(qa/verify.sh)" "Edit(qa/lint-baseline.txt)" "Edit(qa/fix_issue.sh)" "Edit(.claude/**)" "Edit(qa/prs/*.review-*)" \
    "Edit(frontend/vitest.config.ts)" "Edit(frontend/eslint.config.js)" "Edit(frontend/tsconfig*.json)" "Edit(frontend/package*.json)" \
    "Bash(git commit:*)" "Bash(git push:*)" "Bash(git checkout:*)" "Bash(git switch:*)" "Bash(git reset:*)" "Bash(git rebase:*)" "Bash(git stash:*)" \
    "Bash(gh pr:*)" "Bash(gh issue create:*)" "Bash(gh issue edit:*)" "Bash(gh issue comment:*)" "Bash(gh issue close:*)" "Bash(gh api:*)" \
    "Bash(npm install:*)" "Bash(npm i:*)" "Bash(npm ci:*)" \
  --output-format json > "$LOGDIR/fixer.json" 2>>"$LOG"

python3 - "$LOGDIR/fixer.json" <<'PY' | tee -a "$LOG"
import json, sys
d = json.load(open(sys.argv[1]))
den = d.get("permission_denials") or []
print(f"fixer: cost ${d.get('total_cost_usd',0):.2f}, {d.get('duration_ms',0)/1000:.0f}s, denials {len(den)}")
for x in den: print(f"  DENIED {x['tool_name']}: {str(x['tool_input'])[:140]}")
print("--- agent reply ---"); print(d.get("result",""))
PY
RESULT=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('result',''))" "$LOGDIR/fixer.json")
echo "$RESULT" | grep -q "STATUS: READY" || fail "agent did not report READY (see $LOG)"

# ---- 4. Independent checks — the agent's word is not enough
[ -f "qa/prs/$N.md" ] || fail "no PR description at qa/prs/$N.md"
if git diff --quiet && git diff --cached --quiet && [ -z "$(git ls-files --others --exclude-standard -- . ':!qa/prs')" ]; then
  if [ -n "$REVISE" ]; then say "revision made no code change (agent disputed or deferred every item)"; cp "qa/prs/$N.md" "$LOGDIR/pr.md"; echo "PR_BODY=$LOGDIR/pr.md"; exit 3; fi
  fail "agent reported READY but changed nothing"
fi
ADDED=$(git diff -U0 | grep '^+'; git ls-files --others --exclude-standard -- . ':!qa/prs' | xargs cat 2>/dev/null)
echo "$ADDED" | grep -nE "eslint-disable|@ts-ignore|@ts-expect-error|\.(skip|only)\(" >>"$LOG" \
  && fail "gate-weakening pattern found in the change (see $LOG)"
say "re-running the gate independently"
qa/verify.sh >>"$LOG" 2>&1 || fail "independent qa/verify.sh FAILED (see $LOG)"
say "VERIFY: PASS (independent)"

# ---- 5. Commit (only now), never push
git add -A -- . ':!qa/prs'
if [ -n "$REVISE" ]; then MSG="fix: address review feedback, round $ROUND (#$N)"
else MSG="fix: $(echo "$TITLE" | sed -E 's/^\[S[0-9]\] *//') (#$N)"; fi
git commit -q -m "$MSG

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" || fail "commit failed"
cp "qa/prs/$N.md" "$LOGDIR/pr.md"
say "committed $(git rev-parse --short HEAD) on $BRANCH (not pushed)"
git show --stat --oneline HEAD | tee -a "$LOG"
echo "WORKTREE=$WT"
echo "BRANCH=$BRANCH"
echo "PR_BODY=$LOGDIR/pr.md"
