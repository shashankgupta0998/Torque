#!/bin/bash
# Review ONE pull request with the pr-reviewer agent and post the result as a PR COMMENT.
# The agent runs from THIS (trusted) checkout so a PR cannot rewrite its own reviewer;
# the PR's code is checked out read-only in a separate worktree.
# Deterministic facts (diff, mutation check, CI) are computed here, not by the agent.
# Usage: qa/review_pr.sh <pr-number>        Set NO_POST=1 to skip posting to GitHub.
set -uo pipefail

PR="${1:?usage: qa/review_pr.sh <pr-number>}"
MAIN="$(cd "$(dirname "$0")/.." && pwd)"                 # trusted web_torque/
REPO="$(git -C "$MAIN" rev-parse --show-toplevel)"
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
unset ANTHROPIC_API_KEY

RUN="$MAIN/qa/runs/review-$PR-$(date +%Y-%m-%dT%H%M)"; mkdir -p "$RUN"; LOG="$RUN/run.log"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
fail() { say "FAILED: $*"; cleanup; exit 1; }
WT="$REPO/.claude/worktrees/review-$PR"
cleanup() { [ -d "$WT" ] && git -C "$REPO" worktree remove --force "$WT" >>"$LOG" 2>&1; }

# ---- 1. PR facts
# Eval/local mode: LOCAL_BRANCH=<branch> ISSUE=<n> [PR_BODY_FILE=<md>] qa/review_pr.sh <label>
# reviews a local branch as if it were a PR — never posts.
if [ -n "${LOCAL_BRANCH:-}" ]; then
  HEAD="$LOCAL_BRANCH"; ISSUE="${ISSUE:?ISSUE=<n> required with LOCAL_BRANCH}"; NO_POST=1; REF="$HEAD"
  python3 - "$RUN/pr.json" "$PR" "$HEAD" "${PR_BODY_FILE:-}" "$(git -C "$REPO" log -1 --format=%s "$HEAD")" <<'PY'
import json, sys
out, num, head, body_file, title = sys.argv[1:]
body = open(body_file).read() if body_file else ""
json.dump({"number": num, "state": "OPEN", "title": title, "body": body, "headRefName": head}, open(out, "w"))
PY
  echo "local eval run — no CI" > "$RUN/ci.txt"
else
  gh pr view "$PR" --json number,state,title,body,headRefName,baseRefName,files > "$RUN/pr.json" 2>>"$LOG" || fail "cannot read PR #$PR"
  read -r STATE HEAD ISSUE < <(python3 - "$RUN/pr.json" <<'PY'
import json, re, sys
d = json.load(open(sys.argv[1]))
m = re.search(r"(?:Fixes|Closes|Resolves)\s+#(\d+)", d["body"] or "", re.I) or re.match(r"fix/(\d+)-", d["headRefName"])
print(d["state"], d["headRefName"], m.group(1) if m else "none")
PY
)
  [ "$STATE" = "OPEN" ] || fail "PR is $STATE"
  [ "$ISSUE" != "none" ] || fail "PR does not reference an issue (Fixes #N) — nothing to review against"
  gh pr checks "$PR" > "$RUN/ci.txt" 2>&1 || true
  REF="origin/$HEAD"
fi
gh issue view "$ISSUE" --json number,title,body,labels > "$RUN/issue.json" 2>>"$LOG" || fail "cannot read issue #$ISSUE"
say "reviewing PR #$PR ($HEAD) against issue #$ISSUE"

# ---- 2. PR code in a separate, detached worktree
[ -e "$WT" ] && git -C "$REPO" worktree remove --force "$WT" >>"$LOG" 2>&1
if [ -n "${LOCAL_BRANCH:-}" ]; then git -C "$REPO" fetch -q origin main || fail "git fetch failed"
else git -C "$REPO" fetch -q origin main "$HEAD" || fail "git fetch failed"; fi
git -C "$REPO" worktree add -q --detach "$WT" "$REF" >>"$LOG" 2>&1 || fail "worktree add failed"
BASE=$(git -C "$WT" merge-base HEAD origin/main)
git -C "$WT" diff "$BASE"...HEAD > "$RUN/diff.patch"
(cd "$WT/web_torque/frontend" && npm ci --silent >>"$LOG" 2>&1) || fail "npm ci failed"

# ---- 3. Mutation check: run the PR's tests against the BASE versions of the modified source files
FE=web_torque/frontend
cd "$WT"
TESTS=$(git diff --name-only --diff-filter=AM "$BASE" HEAD -- "$FE/src" | grep -E '\.test\.tsx?$' || true)
SRC=$(git diff --name-only --diff-filter=M "$BASE" HEAD -- "$FE/src" | grep -vE '\.test\.tsx?$' || true)
if [ -z "$TESTS" ]; then
  MUT="NO TESTS: the PR adds or changes no frontend test files."
elif [ -z "$SRC" ]; then
  MUT="NOT APPLICABLE: no existing source files were modified (only new files)."
else
  for f in $SRC; do git show "$BASE:$f" > "$f"; done
  REL=$(echo "$TESTS" | sed "s#^$FE/##")
  OUT=$(cd "$FE" && NO_COLOR=1 npx vitest run $REL 2>&1)
  git checkout -q -- $SRC
  [ -z "$(git status --porcelain -- "$FE/src")" ] || fail "worktree not clean after mutation check"
  SUMMARY=$(echo "$OUT" | grep -E "^ *Tests +[0-9]+ (failed|passed)" | tail -1 | sed 's/^ *//')
  if echo "$OUT" | grep -qE "Tests .*failed"; then
    # Behavioural failures: assertion errors AND Testing Library "element not found" (the UI lacks what the test expects).
    # WEAK only if every failure is a setup/import error.
    if echo "$OUT" | grep -qE "AssertionError|expected .* to|TestingLibraryElementError|Unable to find"; then
      MUT="PASS: with the fix reverted, the PR's tests FAIL on assertions ($SUMMARY). The tests prove the fix."
    else
      MUT="WEAK: with the fix reverted, tests fail but not on assertions (likely import/setup errors) ($SUMMARY)."
    fi
  else
    MUT="FAIL: with the fix reverted, the PR's tests still PASS ($SUMMARY). They do not test the bug."
  fi
fi
cd "$MAIN"
echo "$MUT" > "$RUN/mutation.txt"
say "mutation check: $MUT"

# ---- 4. The agent (Opus via its frontmatter), from the trusted checkout
REVIEW="qa/runs/$(basename "$RUN")/review.md"
# A browser verification of THIS exact commit, if one exists — so the reviewer doesn't ask for checks already done
HEADSHA=$(git -C "$WT" rev-parse HEAD); VREP=""
for d in $(ls -td "$MAIN"/qa/runs/verify-"$PR"-*/ 2>/dev/null); do
  [ "$(cat "$d/head.sha" 2>/dev/null)" = "$HEADSHA" ] && [ -f "$d/report.md" ] && { VREP="$d/report.md"; break; }
done
[ -n "$VREP" ] && say "browser verification of this commit found: $VREP"

run_reviewer() {  # $1 = extra instructions (used for the citation-fix retry)
  claude -p --model sonnet "Use the pr-reviewer agent (foreground) to review PR #$PR, which claims to fix issue #$ISSUE.
- PR code (read-only) is checked out at: $WT  (git base commit: $BASE)
- Precomputed inputs in $RUN/: pr.json, issue.json, diff.patch, mutation.txt, ci.txt
${VREP:+- Browser verification of this exact commit (pr-verifier, real browser): $VREP — treat its ✅ rows as proof for browser-only acceptance criteria and do NOT ask for browser checks it already did.
}- Write the review to: $REVIEW
$1
Reply with the agent's final message verbatim." \
    --add-dir "$WT" \
    --allowedTools "Agent" "Read" "Grep" "Glob" "Write(./qa/runs/**)" "Edit(./qa/runs/**)" \
      "Bash(gh pr view:*)" "Bash(gh pr diff:*)" "Bash(gh issue view:*)" \
      "Bash(git -C $WT diff:*)" "Bash(git -C $WT log:*)" "Bash(git -C $WT show:*)" "Bash(git -C $WT grep:*)" \
    --disallowedTools "Read(./qa/evals/**)" "Grep(./qa/evals/**)" "Glob(./qa/evals/**)" "Bash(gh pr review:*)" "Bash(gh pr merge:*)" "Bash(gh pr comment:*)" "Bash(gh pr edit:*)" "Bash(gh pr close:*)" \
      "Bash(gh api:*)" "Bash(git push:*)" "Bash(git commit:*)" "Edit($WT/**)" "Write($WT/**)" \
    --output-format json > "$RUN/reviewer$2.json" 2>>"$LOG"
  python3 - "$RUN/reviewer$2.json" <<'PY' | tee -a "$LOG"
import json, sys
d = json.load(open(sys.argv[1]))
den = d.get("permission_denials") or []
print(f"reviewer: cost ${d.get('total_cost_usd',0):.2f}, {d.get('duration_ms',0)/1000:.0f}s, denials {len(den)}")
for x in den: print(f"  DENIED {x['tool_name']}: {str(x['tool_input'])[:140]}")
print(d.get("result", ""))
PY
  # If the subagent was not allowed to write the file, take the review from its reply
  [ -f "$MAIN/$REVIEW" ] || python3 "$MAIN/qa/lib/extract_report.py" "$RUN/reviewer$2.json" "## 🤖 Agent review" "$MAIN/$REVIEW" 2>/dev/null
}

check_citations() {
  python3 - "$MAIN/$REVIEW" "$WT" <<'PY'
import os, re, sys
review, wt = open(sys.argv[1]).read(), sys.argv[2]
bad = []
for path, a, b in set(re.findall(r"\x60?([\w./-]+\.(?:tsx?|py|jsx?|css|json|md)):(\d+)(?:-(\d+))?", review)):
    cands = [os.path.join(wt, path), os.path.join(wt, "web_torque", path), os.path.join(wt, "web_torque/frontend", path)]
    found = [c for c in cands if os.path.isfile(c)]
    if not found:
        hits = [os.path.join(r, f) for r, _, fs in os.walk(os.path.join(wt, "web_torque")) if "node_modules" not in r
                for f in fs if os.path.join(r, f).endswith("/" + path)]
        found = hits[:1]
    if not found:
        bad.append(f"{path}:{a} (file not found)"); continue
    n = sum(1 for _ in open(found[0], errors="ignore"))
    if int(b or a) > n: bad.append(f"{path}:{b or a} (file has {n} lines)")
print("\n".join(sorted(bad)))
PY
}

run_reviewer "" ""
grep -qE "^\*\*Verdict: (RECOMMEND MERGE|CHANGES REQUESTED|NEEDS HUMAN)\*\*" "$MAIN/$REVIEW" \
  || fail "review file missing or has no valid verdict ($REVIEW)"

# ---- 4b. Machine-check every file:line citation; ONE retry with the exact list before giving up
BAD=$(check_citations)
if [ -n "$BAD" ]; then
  echo "$BAD" > "$RUN/bad_citations.txt"
  say "INVALID citations — retrying once with the list:"; echo "$BAD" | tee -a "$LOG"
  run_reviewer "CORRECTION PASS: your review at $REVIEW cites lines that do not exist:
$BAD
Read each of those files in the PR worktree, fix ONLY those citations (keep findings and verdict unless the correct line changes them), and rewrite the review at the same path." "-retry"
  BAD=$(check_citations)
  [ -z "$BAD" ] || { say "still invalid:"; echo "$BAD" | tee -a "$LOG"; fail "review cites lines that do not exist after a retry — not posting"; }
  say "citations fixed on retry"
fi
say "all file:line citations valid"

# ---- 5. Post as a COMMENT (never approve), unless NO_POST=1
if [ "${NO_POST:-0}" = "1" ]; then
  say "NO_POST=1 — not posting. Review at $MAIN/$REVIEW"
else
  "$MAIN/qa/lib/gh_post.sh" review "$PR" "$MAIN/$REVIEW" >>"$LOG" 2>&1 || fail "posting review failed"
  say "posted review on PR #$PR"
fi
cleanup
grep -m1 "^\*\*Verdict" "$MAIN/$REVIEW"
echo "REVIEW=$MAIN/$REVIEW"
