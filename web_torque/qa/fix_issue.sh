#!/bin/bash
# Fix ONE AFK GitHub issue with the issue-fixer agent, in an isolated git worktree.
# The agent edits + tests; THIS script independently re-verifies and commits. Never pushes.
# Usage: qa/fix_issue.sh <issue-number>
set -uo pipefail

N="${1:?usage: qa/fix_issue.sh <issue-number>}"
MAIN="$(cd "$(dirname "$0")/.." && pwd)"                 # main checkout's web_torque/
REPO="$(git -C "$MAIN" rev-parse --show-toplevel)"        # Torque/
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
unset ANTHROPIC_API_KEY
export TORQE_VENV="$MAIN/.venv"                           # worktrees reuse the main venv for pytest

LOGDIR="$MAIN/qa/runs/fix-$N-$(date +%Y-%m-%dT%H%M)"; mkdir -p "$LOGDIR"; LOG="$LOGDIR/run.log"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
fail() { say "FAILED: $*"; osascript -e "display notification \"$*\" with title \"Torqe fix #$N: FAILED\"" >/dev/null 2>&1; exit 1; }

# ---- 1. Deterministic preflight on the issue (before spending any tokens)
ISSUE=$(gh issue view "$N" --json state,title,labels 2>>"$LOG") || fail "cannot read issue #$N"
read -r STATE LABELS TITLE < <(echo "$ISSUE" | python3 -c "
import json,sys; d=json.load(sys.stdin)
print(d['state'], ','.join(l['name'] for l in d['labels']), d['title'])")
[ "$STATE" = "OPEN" ]              || fail "issue is $STATE"
[[ ",$LABELS," == *",AFK,"* ]]     || fail "issue lacks the AFK label"
[[ ",$LABELS," != *",HITL,"* ]]    || fail "issue is HITL — needs a human decision"

# ---- 2. Isolated worktree on a fresh branch from origin/main
SLUG=$(echo "$TITLE" | sed -E 's/^\[S[0-9]\] *//' | tr 'A-Z' 'a-z' | sed -E 's/[^a-z0-9]+/-/g; s/^-|-$//g' | cut -c1-40 | sed 's/-$//')
BRANCH="fix/$N-$SLUG"
WT="$REPO/.claude/worktrees/fix-$N"
[ -e "$WT" ] && fail "worktree $WT already exists (remove: git worktree remove $WT)"
git -C "$REPO" show-ref --quiet "refs/heads/$BRANCH" && fail "branch $BRANCH already exists"
git -C "$REPO" fetch -q origin main || fail "git fetch failed"
for f in web_torque/.claude/agents/issue-fixer.md web_torque/qa/verify.sh web_torque/frontend/vitest.config.ts; do
  git -C "$REPO" cat-file -e "origin/main:$f" 2>/dev/null || fail "$f is not on origin/main — merge the fixer infrastructure first"
done
git -C "$REPO" worktree add -q -b "$BRANCH" "$WT" origin/main >>"$LOG" 2>&1 || fail "worktree add failed"
cd "$WT/web_torque" || fail "no web_torque/ in worktree"
[ -f .claude/agents/issue-fixer.md ] && [ -x qa/verify.sh ] || fail "fixer infrastructure is not on main yet — merge it first"
say "worktree ready: $WT on $BRANCH"
(cd frontend && npm ci --silent >>"$LOG" 2>&1) || fail "npm ci failed in worktree"

# ---- 3. Run the agent with harness-enforced limits
say "running issue-fixer on #$N"
claude -p --model sonnet "Use the issue-fixer agent (foreground) to fix GitHub issue #$N.
You are already on branch $BRANCH in an isolated worktree; the current directory is web_torque/.
Reply with the agent's final message verbatim." \
  --allowedTools "Agent" "Read" "Grep" "Glob" "Edit(./**)" "Write(./**)" \
    "Bash(gh issue view:*)" "Bash(git status:*)" "Bash(git diff:*)" "Bash(git log:*)" "Bash(git branch --show-current)" \
    "Bash(cd:*)" "Bash(npm test:*)" "Bash(npx vitest:*)" "Bash(npx tsc:*)" "Bash(npx eslint:*)" "Bash(npm run lint:*)" \
    "Bash(qa/verify.sh:*)" "Bash(./qa/verify.sh:*)" "Bash(bash qa/verify.sh:*)" "Bash($WT/web_torque/qa/verify.sh:*)" \
    "Bash(tail:*)" "Bash(head:*)" "Bash(pytest:*)" "Bash($TORQE_VENV/bin/pytest:*)" "Bash($TORQE_VENV/bin/python -m pytest:*)" \
  --disallowedTools "Edit(qa/verify.sh)" "Edit(qa/lint-baseline.txt)" "Edit(qa/fix_issue.sh)" "Edit(.claude/**)" \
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
git diff --quiet && git diff --cached --quiet && [ -z "$(git ls-files --others --exclude-standard -- . ':!qa/prs')" ] \
  && fail "agent reported READY but changed nothing"
ADDED=$(git diff -U0; git ls-files --others --exclude-standard -- . ':!qa/prs' | xargs cat 2>/dev/null)
echo "$ADDED" | grep -nE "eslint-disable|@ts-ignore|@ts-expect-error|\.(skip|only)\(" >>"$LOG" \
  && fail "gate-weakening pattern found in the change (see $LOG)"
[ -f "qa/prs/$N.md" ] || fail "no PR description at qa/prs/$N.md"
say "re-running the gate independently"
qa/verify.sh >>"$LOG" 2>&1 || fail "independent qa/verify.sh FAILED (see $LOG)"
say "VERIFY: PASS (independent)"

# ---- 5. Commit (only now), never push
git add -A -- . ':!qa/prs'
git commit -q -m "fix: $(echo "$TITLE" | sed -E 's/^\[S[0-9]\] *//') (#$N)

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" || fail "commit failed"
cp "qa/prs/$N.md" "$LOGDIR/pr.md"
say "committed $(git rev-parse --short HEAD) on $BRANCH (not pushed)"
git show --stat --oneline HEAD | tee -a "$LOG"
osascript -e "display notification \"READY for review on $BRANCH\" with title \"Torqe fix #$N\"" >/dev/null 2>&1
echo "WORKTREE=$WT"
echo "PR_BODY=$LOGDIR/pr.md"
