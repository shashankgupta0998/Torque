#!/bin/bash
# Answer the unanswered review feedback on ONE open agent PR with the review-responder agent.
#   qa/respond_to_review.sh <PR>     NO_PUSH=1 → stop before pushing · NO_POST=1 → no PR comment · NO_REREVIEW=1 → skip the re-review
#   LOCAL_BRANCH=<branch> ISSUE=<n> FEEDBACK_FILE=<review.md> qa/respond_to_review.sh <label>     eval/local: never pushes or posts
#
# What is feedback, and whether any is unanswered, is decided by code (qa/lib/pr_feedback.py), not by the agent.
# The agent (trusted definition from this checkout) edits; THIS script decides whether the response is acceptable:
#   every feedback item answered (FIXED / DISPUTED / LEFT FOR HUMAN) · no gate-weakening · no protected file touched ·
#   no test deleted · FIXED ⇔ a code change exists · qa/verify.sh PASS
# Then: commit, normal push (never force), post the response as a COMMENT, re-run the reviewer on the new commit.
# Exit codes: 0 responded with a commit · 1 failed · 3 responded without a code change · 4 nothing to respond to
set -uo pipefail

PR="${1:?usage: qa/respond_to_review.sh <pr-number>}"
MAIN="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(git -C "$MAIN" rev-parse --show-toplevel)"
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
unset ANTHROPIC_API_KEY
export TORQE_VENV="$MAIN/.venv"
MAX_FILES="${MAX_FILES:-8}"
RUN="$MAIN/qa/runs/respond-$PR-$(date +%Y-%m-%dT%H%M)"; mkdir -p "$RUN"; LOG="$RUN/run.log"
WT="$REPO/.claude/worktrees/respond-$PR"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
cleanup() { [ -d "$WT" ] && git -C "$REPO" worktree remove --force "$WT" >>"$LOG" 2>&1; }
fail() { say "FAILED: $*"; cleanup; exit 1; }
kv()   { grep -E "^$1=" | tail -1 | cut -d= -f2-; }

# ---- 1. Preflight + collect the unanswered feedback (before spending any tokens)
if [ -n "${LOCAL_BRANCH:-}" ]; then
  HEAD="$LOCAL_BRANCH"; ISSUE="${ISSUE:?ISSUE=<n> required with LOCAL_BRANCH}"; REF="$HEAD"; NO_PUSH=1; NO_POST=1; NO_REREVIEW=1
  [ -f "${FEEDBACK_FILE:-}" ] || fail "FEEDBACK_FILE=<review.md> required with LOCAL_BRANCH"
  FB=$(python3 "$MAIN/qa/lib/pr_feedback.py" --file "$FEEDBACK_FILE" --md "$RUN/feedback.md" --json "$RUN/feedback.json" 2>>"$LOG") || fail "cannot read feedback file"
else
  gh pr view "$PR" --json state,headRefName,mergeable,title,body > "$RUN/pr.json" 2>>"$LOG" || fail "cannot read PR #$PR"
  read -r STATE HEAD MERGEABLE ISSUE < <(python3 - "$RUN/pr.json" <<'PY'
import json, re, sys
d = json.load(open(sys.argv[1]))
m = re.search(r"(?:Fixes|Closes|Resolves)\s+#(\d+)", d["body"] or "", re.I) or re.match(r"fix/(\d+)-", d["headRefName"])
print(d["state"], d["headRefName"], d["mergeable"], m.group(1) if m else "none")
PY
)
  [ "$STATE" = "OPEN" ] || fail "PR is $STATE"
  [[ "$HEAD" == fix/* ]] || fail "branch $HEAD is not an agent branch (fix/*) — agents never push to other branches"
  [ "$MERGEABLE" != "CONFLICTING" ] || fail "PR conflicts with main — run qa/resolve_conflicts.sh $PR first"
  [ "$ISSUE" != "none" ] || fail "PR does not reference an issue (Fixes #N)"
  REF="origin/$HEAD"
  FB=$(python3 "$MAIN/qa/lib/pr_feedback.py" "$PR" --md "$RUN/feedback.md" --json "$RUN/feedback.json" 2>>"$LOG") || fail "cannot collect feedback for PR #$PR"
fi
STATUS=$(echo "$FB" | kv STATUS); ITEMS=$(echo "$FB" | kv ITEMS); ROUND=$(( $(echo "$FB" | kv ROUNDS) + 1 ))
say "feedback: $STATUS · $ITEMS item(s) · round $ROUND · $(echo "$FB" | kv IGNORED) comment(s) from untrusted authors ignored"
case "$STATUS" in
  respond) ;;
  nothing) say "nothing to respond to on PR #$PR"; exit 4 ;;
  *) fail "PR #$PR already had $((ROUND - 1)) agent response(s) and still has open feedback — a human takes over" ;;
esac
IDS=$(python3 -c "import json,sys; print(' '.join(i['id'] for i in json.load(open(sys.argv[1]))['items']))" "$RUN/feedback.json")
gh issue view "$ISSUE" --json number,title,body,labels > "$RUN/issue.json" 2>>"$LOG" || fail "cannot read issue #$ISSUE"

# ---- 2. The PR's code in an isolated, detached worktree
cleanup
if [ -n "${LOCAL_BRANCH:-}" ]; then git -C "$REPO" fetch -q origin main || fail "git fetch failed"
else git -C "$REPO" fetch -q origin main "$HEAD" || fail "git fetch failed"; fi
git -C "$REPO" worktree add -q --detach "$WT" "$REF" >>"$LOG" 2>&1 || fail "worktree add failed"
cd "$WT" || fail "no worktree"
START=$(git rev-parse HEAD)
git diff "$(git merge-base HEAD origin/main)"...HEAD > "$RUN/diff.patch"
(cd web_torque/frontend && npm ci --silent >>"$LOG" 2>&1) || fail "npm ci failed"

# ---- 3. The agent (trusted definition) responds — harness-enforced limits, same as the fixer
python3 "$MAIN/qa/lib/agent_def.py" "$MAIN/.claude/agents/review-responder.md" review-responder-trusted > "$RUN/agents.json" || fail "agent def"
cd "$WT/web_torque"
say "running review-responder on $ITEMS item(s): $IDS"
claude -p --model sonnet "Use the review-responder-trusted agent (foreground) to answer the review feedback on PR #$PR (fixes issue #$ISSUE), response round $ROUND.
- Feedback items to answer ($IDS): $RUN/feedback.md
- Issue: $RUN/issue.json · The PR's current change vs main: $RUN/diff.patch
- You are in web_torque/ of an isolated worktree holding the PR's code (branch $HEAD).
Reply with the agent's final message verbatim, including the full '## 🔧 Review response' report." \
  --agents "$RUN/agents.json" \
  --allowedTools "Agent" "Read" "Grep" "Glob" "Edit(./**)" "Write(./**)" \
    "Bash(gh issue view:*)" "Bash(git status:*)" "Bash(git diff:*)" "Bash(git log:*)" "Bash(git show:*)" \
    "Bash(cd:*)" "Bash(npm test:*)" "Bash(npx vitest:*)" "Bash(npx tsc:*)" "Bash(npx eslint:*)" "Bash(npm run lint:*)" \
    "Bash(qa/verify.sh:*)" "Bash(./qa/verify.sh:*)" "Bash(bash qa/verify.sh:*)" "Bash($WT/web_torque/qa/verify.sh:*)" \
    "Bash(tail:*)" "Bash(head:*)" "Bash(pytest:*)" "Bash($TORQE_VENV/bin/pytest:*)" "Bash($TORQE_VENV/bin/python -m pytest:*)" \
  --disallowedTools "Read(./qa/evals/**)" "Grep(./qa/evals/**)" "Glob(./qa/evals/**)" "Edit(qa/**)" "Edit(.claude/**)" \
    "Edit(frontend/vitest.config.ts)" "Edit(frontend/eslint.config.js)" "Edit(frontend/tsconfig*.json)" "Edit(frontend/package*.json)" \
    "Bash(git add:*)" "Bash(git commit:*)" "Bash(git push:*)" "Bash(git checkout:*)" "Bash(git switch:*)" "Bash(git reset:*)" "Bash(git rebase:*)" "Bash(git stash:*)" \
    "Bash(gh pr:*)" "Bash(gh issue create:*)" "Bash(gh issue edit:*)" "Bash(gh issue comment:*)" "Bash(gh issue close:*)" "Bash(gh api:*)" \
    "Bash(npm install:*)" "Bash(npm i:*)" "Bash(npm ci:*)" \
  --output-format json > "$RUN/responder.json" 2>>"$LOG"
cd "$WT"
python3 - "$RUN/responder.json" <<'PY' | tee -a "$LOG"
import json, sys
d = json.load(open(sys.argv[1])); den = d.get("permission_denials") or []
print(f"responder: cost ${d.get('total_cost_usd',0):.2f}, {d.get('duration_ms',0)/1000:.0f}s, denials {len(den)}")
for x in den: print(f"  DENIED {x['tool_name']}: {str(x['tool_input'])[:140]}")
print("--- agent reply ---"); print(d.get("result", ""))
PY
RESULT=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('result',''))" "$RUN/responder.json")
echo "$RESULT" | grep -q "STATUS: READY" || fail "agent did not report READY (see $LOG)"
RESPONSE="$RUN/response.md"
python3 "$MAIN/qa/lib/extract_report.py" "$RUN/responder.json" "## 🔧 Review response" "$RESPONSE" || fail "agent returned no response report"

# ---- 4. Independent checks — the agent's word is not enough
[ "$(git rev-parse HEAD)" = "$START" ] || fail "agent moved HEAD — it must never commit"
git add -A -N . >>"$LOG" 2>&1                                 # make new files visible to git diff, stage nothing
CHANGED=$(git diff --name-only HEAD)
# 4a. every feedback item answered exactly once, with a valid outcome; FIXED ⇔ a code change exists
python3 - "$RESPONSE" "$([ -n "$CHANGED" ] && echo 1 || echo 0)" $IDS <<'PY' | tee -a "$LOG" || fail "response does not answer the feedback honestly (see $LOG)"
import re, sys
text, changed, ids = open(sys.argv[1]).read(), sys.argv[2] == "1", sys.argv[3:]
rows = dict(re.findall(r"^\|\s*(F\d+)\s*\|[^\n]*?\|\s*(FIXED|DISPUTED|LEFT FOR HUMAN)\s*\|[ \t]*[^|\s]", text, re.M))
seen = re.findall(r"^\|\s*(F\d+)\s*\|", text, re.M)
bad = [f"{i}: no row with a valid outcome and a detail" for i in ids if i not in rows]
bad += [f"{i}: answered more than once" for i in ids if seen.count(i) > 1] + [f"{i}: not a feedback item" for i in set(seen) - set(ids)]
fixed = sum(v == "FIXED" for v in rows.values())
if fixed and not changed: bad.append(f"{fixed} item(s) marked FIXED but no file changed")
if changed and not fixed: bad.append("files changed but no item is marked FIXED")
print(f"response check: {len(ids)} item(s) · " + " · ".join(f"{k} {sum(v == k for v in rows.values())}" for k in ("FIXED", "DISPUTED", "LEFT FOR HUMAN")))
for b in bad: print(f"  BAD {b}")
sys.exit(1 if bad else 0)
PY
if [ -n "$CHANGED" ]; then
  # 4b. protected files, size, gate-weakening, lost tests
  echo "$CHANGED" | grep -nE '^web_torque/(qa/|\.claude/|frontend/(vitest\.config|eslint\.config|tsconfig|package))|^\.github/' >>"$LOG" \
    && fail "response touches a protected file (qa/, .claude/, CI or tool config)"
  [ "$(echo "$CHANGED" | wc -l)" -le "$MAX_FILES" ] || fail "response changes more than $MAX_FILES files — too large for a review response"
  git diff -U0 HEAD | grep '^+' | grep -nE "eslint-disable|@ts-ignore|@ts-expect-error|\.(skip|only)\(" >>"$LOG" \
    && fail "gate-weakening pattern added by the response (see $LOG)"
  python3 - $(echo "$CHANGED" | grep -E '\.test\.tsx?$|(^|/)tests/.*\.py$') <<'PY' | tee -a "$LOG" || fail "the response deleted tests (see $LOG)"
import os, re, subprocess, sys
pat, lost = re.compile(r"^\s*(?:it|test)(?:\.each\([^)]*\))?\(|^\s*(?:async\s+)?def test_", re.M), []
for f in sys.argv[1:]:
    old = subprocess.run(["git", "show", f"HEAD:{f}"], capture_output=True, text=True)
    if old.returncode: continue                      # new test file
    before, after = len(pat.findall(old.stdout)), len(pat.findall(open(f).read())) if os.path.exists(f) else 0
    if after < before: lost.append(f"{f}: {before} tests before, {after} after")
print(f"test-count check: {len(sys.argv) - 1} test file(s) changed · lost {len(lost)}")
for l in lost: print(f"  LOST {l}")
sys.exit(1 if lost else 0)
PY
  say "re-running the gate independently"
  (cd web_torque && qa/verify.sh >>"$LOG" 2>&1) || fail "independent qa/verify.sh FAILED (see $LOG)"
  say "VERIFY: PASS (independent)"

  # ---- 5. Commit; normal push (history only grows — no force)
  git add -A . || fail "git add failed"
  git -c user.name="$(git -C "$REPO" config user.name)" -c user.email="$(git -C "$REPO" config user.email)" \
      commit -q -m "fix: address review feedback, response round $ROUND (#$ISSUE)

Changed by the review-responder agent; runner verified: every feedback item answered,
no gate weakening, no test deleted, no protected file touched, qa/verify.sh PASS.

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" || fail "commit failed"
  say "committed $(git rev-parse --short HEAD)"; git show --stat --oneline HEAD | tee -a "$LOG"
  RC=0
else
  say "no code change — every item was disputed or left for a human"
  RC=3
fi
echo "RESPONSE=$RESPONSE"
if [ "${NO_PUSH:-0}" = "1" ]; then
  say "NO_PUSH=1 — not pushed, not posted (worktree kept at $WT)"; echo "WORKTREE=$WT"; echo "COMMIT=$(git rev-parse HEAD)"; echo "RESPONDED=$PR"; exit $RC
fi
if [ $RC -eq 0 ]; then
  git push -q origin "HEAD:refs/heads/$HEAD" >>"$LOG" 2>&1 || fail "push failed (branch moved? not forcing)"
  say "pushed to $HEAD"
fi
# The response comment is the round marker: it must be posted, or the same feedback would be answered again.
if [ "${NO_POST:-0}" != "1" ]; then
  "$MAIN/qa/lib/gh_post.sh" comment "$PR" "$RESPONSE" >>"$LOG" 2>&1 || fail "pushed, but posting the response FAILED — post $RESPONSE by hand before the next run"
  say "posted response on PR #$PR"
fi
cleanup
echo "RESPONDED=$PR"
# ---- 6. New commit → the reviewer looks again (its verdict decides whether another round is needed)
if [ $RC -eq 0 ] && [ "${NO_REREVIEW:-0}" != "1" ]; then
  say "re-running the reviewer on the new commit"
  OUT=$("$MAIN/qa/review_pr.sh" "$PR" 2>&1); echo "$OUT" >> "$LOG"
  V=$(echo "$OUT" | grep -m1 -oE "Verdict: (RECOMMEND MERGE|CHANGES REQUESTED|NEEDS HUMAN)" | cut -d' ' -f2-)
  say "re-review: ${V:-FAILED (see $LOG)}"
  echo "VERDICT=${V:-REVIEW FAILED}"
fi
exit $RC
